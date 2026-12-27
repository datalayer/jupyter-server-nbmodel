# Copyright (c) 2024-2025 Datalayer, Inc.
#
# Distributed under the terms of the Modified BSD License.

"""The Loro collaboration backend: its routes, its rooms and their files."""

import asyncio
import json

import nbformat
import pytest
from jupyter_client.kernelspec import NATIVE_KERNEL_NAME
from jupyter_server.auth import Authorizer
from loro import LoroDoc
from loro_sync.client import RoomClient, RoomError, RoomRefused
from loro_sync.kinds.notebook import NotebookHandler
from nbmodel import NotebookModel
from tornado.httpclient import HTTPClientError

from jupyter_server_nbmodel.loro_service import path_room_id, room_id_path
from jupyter_server_nbmodel.loro_store import merge_notebook, normalize_notebook
from jupyter_server_nbmodel.tests.test_handlers import (
    TEST_TIMEOUT,
    pending_kernel_is_ready,  # noqa: F401 - fixture
    wait_for_request,
)

# What the test authorizer lets the user do with contents.
_ALLOWED = {"read": True, "write": True}


class _ContentsAuthorizer(Authorizer):
    def is_authorized(self, handler, user, action, resource):
        if resource == "contents":
            return _ALLOWED.get(action, True)
        return True


@pytest.fixture
def allowed(monkeypatch):
    """Sets what the user may do with contents: ``allowed(read=True, write=False)``."""

    def _(**actions):
        for action, value in actions.items():
            monkeypatch.setitem(_ALLOWED, action, value)

    return _


@pytest.fixture
def use_file_ids(request):
    """Whether the server runs the file id extension (it does unless a test
    is parametrized otherwise)."""
    return getattr(request, "param", True)


@pytest.fixture
def jp_server_config(jp_server_config, use_file_ids):
    config = dict(jp_server_config)
    server = dict(config["ServerApp"])
    # A real token: the WebSocket has to bring it.
    del server["token"]
    server["authorizer_class"] = _ContentsAuthorizer
    server["jpserver_extensions"] = {
        **server["jpserver_extensions"],
        "jupyter_server_fileid": use_file_ids,
    }
    config["ServerApp"] = server
    config["Extension"] = {
        **config["Extension"],
        "loro_save_delay": 0.2,
        "loro_file_poll_interval": 0.2,
    }
    return config


@pytest.fixture
def service(jp_serverapp):
    return jp_serverapp.web_app.settings["nbmodel_loro_service"]


@pytest.fixture
def write_notebook(jp_root_dir):
    def _(notebook, path="test.ipynb"):
        target = jp_root_dir.joinpath(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(nbformat.writes(notebook, version=4))
        return target

    return _


@pytest.fixture
def open_session(jp_fetch):
    async def _(path="test.ipynb"):
        response = await jp_fetch("api", "loro", "session", path, method="PUT", body="{}")
        return json.loads(response.body)

    return _


@pytest.fixture
def connect(jp_serverapp, jp_fetch, jp_http_port, jp_base_url):
    """Connects `loro_sync` clients to a notebook room, as a browser or an
    agent would. They are closed by the test (``async with``).

    `jp_fetch` is what makes the test server listen on its port.
    """

    def _(room_id, token=..., doc=None):
        if token is ...:
            token = jp_serverapp.identity_provider.token
        base = f"ws://127.0.0.1:{jp_http_port}{jp_base_url}api/loro/ws"
        return RoomClient(base, "notebook", room_id, token=token, doc=doc, reconnect=False)

    return _


async def eventually(predicate, timeout=5.0):
    """Wait until `predicate()` is true."""
    deadline = asyncio.get_running_loop().time() + timeout
    while not predicate():
        if asyncio.get_running_loop().time() > deadline:
            msg = "The condition was not met in time."
            raise AssertionError(msg)
        await asyncio.sleep(0.02)


def _notebook():
    return nbformat.v4.new_notebook(
        cells=[
            nbformat.v4.new_markdown_cell("# Title", id="title"),
            nbformat.v4.new_code_cell(
                "print('a')",
                id="first",
                execution_count=1,
                outputs=[nbformat.v4.new_output("stream", name="stdout", text="a\n")],
            ),
            nbformat.v4.new_code_cell("b = 2", id="second"),
        ],
        metadata={"kernelspec": {"name": "python3", "display_name": "Python 3"}},
    )


def _ids(model):
    return [cell["id"] for cell in model.as_dict()["cells"]]


# -- the backend flag


@pytest.mark.parametrize("collaboration_backend", ["loro", "yjs"], indirect=True)
async def test_backend_flag_selects_the_routes(jp_serverapp, jp_fetch, collaboration_backend):
    """Loro hosts its own rooms; with Yjs there is no Loro route at all."""
    settings = jp_serverapp.web_app.settings
    assert settings["nbmodel_collaboration_backend"] == collaboration_backend
    # What the JupyterLab extension reads from the page.
    assert settings["page_config_data"]["nbmodelCollaborationBackend"] == collaboration_backend
    if collaboration_backend == "loro":
        assert settings["nbmodel_loro_service"] is not None
        # No jupyter-collaboration in the server.
        assert "jupyter_server_ydoc" not in settings
    else:
        assert settings["nbmodel_loro_service"] is None
        with pytest.raises(HTTPClientError) as error:
            await jp_fetch("api", "loro", "session", "test.ipynb", method="PUT", body="{}")
        assert error.value.code == 404


def test_backend_defaults_to_the_environment(monkeypatch):
    from jupyter_server_nbmodel.extension import BACKEND_ENV, Extension

    assert Extension().collaboration_backend == "loro"
    monkeypatch.setenv(BACKEND_ENV, "yjs")
    assert Extension().collaboration_backend == "yjs"
    monkeypatch.setenv(BACKEND_ENV, "automerge")
    with pytest.raises(ValueError, match="must be one of"):
        Extension().collaboration_backend  # noqa: B018


# -- the session route


async def test_session_resolves_a_path_to_its_file_id(
    jp_serverapp, write_notebook, open_session, service
):
    write_notebook(_notebook())

    session = await open_session()

    file_id = jp_serverapp.web_app.settings["file_id_manager"].get_id("test.ipynb")
    assert session == {"roomId": file_id, "fileId": file_id, "format": "json", "type": "notebook"}
    # Stable: asked again, the same room.
    assert await open_session() == session
    assert service.path_of(file_id) == "test.ipynb"


@pytest.mark.parametrize("use_file_ids", [False], indirect=True)
async def test_session_without_file_ids_derives_the_room_from_the_path(
    write_notebook, open_session, connect, service
):
    write_notebook(_notebook(), "folder/my notebook.ipynb")

    session = await open_session("folder/my notebook.ipynb")

    room_id = path_room_id("folder/my notebook.ipynb")
    assert session == {"roomId": room_id, "format": "json", "type": "notebook"}
    assert room_id_path(room_id) == "folder/my notebook.ipynb"
    assert service.path_of(room_id) == "folder/my notebook.ipynb"
    async with connect(room_id) as client:
        assert _ids(NotebookModel(client.doc)) == ["title", "first", "second"]


async def test_session_refuses_what_is_not_a_notebook(jp_root_dir, jp_fetch):
    jp_root_dir.joinpath("notes.txt").write_text("hello")

    with pytest.raises(HTTPClientError) as missing:
        await jp_fetch("api", "loro", "session", "nowhere.ipynb", method="PUT", body="{}")
    with pytest.raises(HTTPClientError) as text:
        await jp_fetch("api", "loro", "session", "notes.txt", method="PUT", body="{}")
    with pytest.raises(HTTPClientError) as other_type:
        await jp_fetch(
            "api", "loro", "session", "notes.txt", method="PUT", body=json.dumps({"type": "file"})
        )

    assert missing.value.code == 404
    assert text.value.code == 400
    assert other_type.value.code == 400


async def test_session_needs_the_right_to_read(write_notebook, jp_fetch, allowed):
    write_notebook(_notebook())
    allowed(write=False)

    with pytest.raises(HTTPClientError) as error:
        await jp_fetch("api", "loro", "session", "test.ipynb", method="PUT", body="{}")

    assert error.value.code == 403


# -- the WebSocket


async def test_websocket_needs_jupyter_authentication(
    write_notebook, open_session, connect, service
):
    write_notebook(_notebook())
    room_id = (await open_session())["roomId"]

    # The handshake is answered 403: there is no WebSocket to sync on.
    with pytest.raises(RoomError, match="Connection lost"):
        await connect(room_id, token=None).connect()
    with pytest.raises(RoomError, match="Connection lost"):
        await connect(room_id, token="not-the-token").connect()  # noqa: S106
    assert service.server.connections() == []

    async with connect(room_id) as client:
        assert client.access == "update"


async def test_websocket_writer_updates_and_reader_views(
    write_notebook, open_session, connect, service, allowed
):
    write_notebook(_notebook())
    room_id = (await open_session())["roomId"]

    async with connect(room_id) as writer:
        assert writer.access == "update"
        assert not writer.read_only

        allowed(write=False)
        async with connect(room_id) as reader:
            assert reader.access == "view"
            assert reader.read_only
            assert _ids(NotebookModel(reader.doc)) == ["title", "first", "second"]

            NotebookModel(reader.doc).set_cell_source("second", "refused = True")
            await reader.flush()
            await eventually(lambda: reader.last_error is not None)
            assert reader.last_error[0] == "read_only"

            NotebookModel(writer.doc).set_cell_source("second", "b = 3")
            await writer.flush()
            room = service.server.get_room("notebook", room_id)
            await eventually(lambda: NotebookModel(room.doc).get_cell_source("second") == "b = 3")

    allowed(read=False)
    with pytest.raises(RoomRefused) as refused:
        await connect(room_id).connect()
    assert refused.value.code == 4003


async def test_websocket_only_serves_notebooks(write_notebook, open_session, jp_serverapp, connect):
    write_notebook(_notebook())
    room_id = (await open_session())["roomId"]
    client = connect(room_id)
    client.kind = "document"

    with pytest.raises(RoomRefused) as refused:
        await client.connect()

    assert refused.value.code == 4004


async def test_unknown_room_is_refused(connect):
    with pytest.raises(RoomRefused) as refused:
        await connect("no-such-room").connect()

    assert refused.value.code == 4003


# -- the notebook file


async def test_file_round_trip(jp_root_dir, write_notebook, open_session, connect, service):
    target = write_notebook(_notebook())
    written = target.read_text()
    room_id = (await open_session())["roomId"]

    async with connect(room_id) as client:
        model = NotebookModel(client.doc)
        loaded = model.as_dict()
        assert [cell["id"] for cell in loaded["cells"]] == ["title", "first", "second"]
        assert loaded["cells"][0] == {
            "id": "title",
            "cell_type": "markdown",
            "source": "# Title",
            "metadata": {},
        }
        assert loaded["cells"][1]["outputs"] == [
            {"output_type": "stream", "name": "stdout", "text": "a\n"}
        ]
        assert loaded["metadata"]["kernelspec"]["name"] == "python3"
        assert model.get_state("document_id") == room_id

        # Opening a notebook does not write its file.
        await asyncio.sleep(0.6)
        assert target.read_text() == written

        model.set_cell_source("second", "b = 20")
        model.add_markdown_cell("The end")
        await client.flush()

        def saved():
            return "b = 20" in target.read_text()

        await eventually(saved)

    on_disk = nbformat.read(target, as_version=4)
    nbformat.validate(on_disk)
    assert [cell["source"] for cell in on_disk["cells"]] == [
        "# Title",
        "print('a')",
        "b = 20",
        "The end",
    ]
    assert on_disk["cells"][1]["outputs"][0]["text"] == "a\n"
    assert on_disk["cells"][1]["execution_count"] == 1

    # The snapshot is kept outside the notebooks' folder.
    snapshots = list(service.store.snapshot_dir.glob("*.loro"))
    assert len(snapshots) == 1
    assert jp_root_dir not in snapshots[0].parents


async def test_cold_load_takes_the_snapshot_and_its_history(
    write_notebook, open_session, connect, service
):
    """A client that kept its document rejoins a room reloaded from disk
    without doubling the notebook."""
    write_notebook(_notebook())
    room_id = (await open_session())["roomId"]
    async with connect(room_id) as client:
        doc = client.doc
        NotebookModel(doc).set_cell_source("second", "b = 20")
        await client.flush()
        room = service.server.get_room("notebook", room_id)
        await eventually(lambda: NotebookModel(room.doc).get_cell_source("second") == "b = 20")
    assert await service.server.evict("notebook", room_id)
    assert service.server.get_room("notebook", room_id) is None

    # Written while offline, on the document the client kept.
    NotebookModel(doc).set_cell_source("title", "# Offline title")
    async with connect(room_id, doc=doc) as client:
        await client.flush()
        room = service.server.get_room("notebook", room_id)
        await eventually(lambda: NotebookModel(room.doc).get_cell_source("title") == "# Offline title")
        assert _ids(NotebookModel(room.doc)) == ["title", "first", "second"]
        assert _ids(NotebookModel(client.doc)) == ["title", "first", "second"]
        assert NotebookModel(client.doc).get_cell_source("second") == "b = 20"
        assert len(room.doc.get_tree("notebook").roots) == 1


async def test_file_changed_outside_an_open_room_is_merged(
    write_notebook, open_session, connect, service
):
    """git, an editor or a script rewrites the notebook while it is open: the
    room takes the change cell by cell, and keeps what was typed meanwhile."""
    target = write_notebook(_notebook())
    room_id = (await open_session())["roomId"]

    async with connect(room_id) as client, connect(room_id) as other:
        model = NotebookModel(client.doc)
        # Typed in the room, not saved yet when the file changes.
        model.set_cell_source("title", "# Title typed in the room")
        await client.flush()

        changed = _notebook()
        changed["cells"][1]["source"] = "print('changed on disk')"
        changed["cells"][1]["outputs"] = []
        del changed["cells"][2]
        changed["cells"].append(nbformat.v4.new_code_cell("c = 3", id="third"))
        changed["metadata"]["tags"] = ["from-disk"]
        write_notebook(changed)

        await eventually(lambda: "third" in _ids(model))
        await eventually(lambda: "third" in _ids(NotebookModel(other.doc)))
        merged = model.as_dict()
        assert [cell["id"] for cell in merged["cells"]] == ["title", "first", "third"]
        assert merged["cells"][0]["source"] == "# Title typed in the room"
        assert merged["cells"][1]["source"] == "print('changed on disk')"
        assert merged["cells"][1]["outputs"] == []
        assert merged["cells"][2]["source"] == "c = 3"
        assert merged["metadata"]["tags"] == ["from-disk"]
        assert NotebookModel(other.doc).as_dict() == merged
        assert service.store.external_merges == 1

        # The file then holds the merge, and writing it is not taken for
        # another outside change.
        def saved():
            return "typed in the room" in target.read_text()

        await eventually(saved)
        await asyncio.sleep(0.6)
        assert service.store.external_merges == 1
        on_disk = nbformat.read(target, as_version=4)
        assert [cell["id"] for cell in on_disk["cells"]] == ["title", "first", "third"]
        assert _ids(model) == ["title", "first", "third"]


async def test_file_changed_while_the_room_was_closed_is_merged_into_its_history(
    write_notebook, open_session, connect, service
):
    """The Yjs path's failure: a client reconnects with its history to a room
    rebuilt from a changed file, and the content is there twice."""
    write_notebook(_notebook())
    room_id = (await open_session())["roomId"]
    async with connect(room_id) as client:
        doc = client.doc
        assert _ids(NotebookModel(doc)) == ["title", "first", "second"]
    assert await service.server.evict("notebook", room_id)

    changed = _notebook()
    changed["cells"][0]["source"] = "# Title changed on disk"
    changed["cells"].insert(1, nbformat.v4.new_markdown_cell("Inserted on disk", id="inserted"))
    write_notebook(changed)

    async with connect(room_id, doc=doc) as client:
        model = NotebookModel(client.doc)
        assert _ids(model) == ["title", "inserted", "first", "second"]
        assert model.get_cell_source("title") == "# Title changed on disk"
        assert len(client.doc.get_tree("notebook").roots) == 1
    assert service.store.external_merges == 1


def _room_model(notebook):
    doc = LoroDoc()
    NotebookHandler().import_canonical(doc, normalize_notebook(notebook))
    doc.commit()
    return NotebookModel(doc)


def test_merge_notebook_applies_only_what_the_file_changed():
    base = normalize_notebook(_notebook())
    model = _room_model(base)
    # The room moved on: a new cell, and an edit of `second`.
    model.insert_cell(1, "room = True", cell_id="room-cell")
    model.set_cell_source("second", "b = 2  # room")

    incoming = normalize_notebook(_notebook())
    incoming["cells"][1]["source"] = "print('disk')"
    incoming["cells"][1]["metadata"] = {"tags": ["disk"]}
    incoming["cells"][1]["execution_count"] = 5
    incoming["cells"][0]["cell_type"] = "raw"

    assert merge_notebook(model, base, incoming) is True
    model.doc.commit()

    cells = {cell["id"]: cell for cell in model.as_dict()["cells"]}
    assert list(cells) == ["title", "room-cell", "first", "second"]
    assert cells["title"]["cell_type"] == "raw"
    assert cells["first"]["source"] == "print('disk')"
    assert cells["first"]["metadata"] == {"tags": ["disk"]}
    assert cells["first"]["execution_count"] == 5
    assert cells["second"]["source"] == "b = 2  # room"
    # Applied again, nothing left to do.
    assert merge_notebook(model, incoming, incoming) is False


def test_merge_notebook_follows_a_reorder_and_metadata():
    base = normalize_notebook(_notebook())
    model = _room_model(base)
    incoming = normalize_notebook(_notebook())
    incoming["cells"].reverse()
    del incoming["metadata"]["kernelspec"]
    incoming["metadata"]["language_info"] = {"name": "python"}

    assert merge_notebook(model, base, incoming) is True
    model.doc.commit()

    merged = model.as_dict()
    assert [cell["id"] for cell in merged["cells"]] == ["second", "first", "title"]
    assert merged["metadata"] == {"language_info": {"name": "python"}}


def test_normalize_notebook_gives_ids_to_old_notebooks():
    old = {
        "nbformat": 4,
        "nbformat_minor": 2,
        "metadata": {},
        "cells": [
            {"cell_type": "markdown", "source": ["a\n", "b"], "metadata": {}},
            {
                "cell_type": "code",
                "source": "1",
                "metadata": {},
                "execution_count": None,
                "outputs": [{"output_type": "stream", "name": "stdout", "text": ["x\n", "y\n"]}],
            },
        ],
    }

    first = normalize_notebook(old)
    again = normalize_notebook(old, [cell["id"] for cell in first["cells"]])

    assert first["nbformat_minor"] == 5
    assert first["cells"][0]["source"] == "a\nb"
    assert first["cells"][1]["outputs"][0]["text"] == "x\ny\n"
    assert all(cell["id"] for cell in first["cells"])
    assert [cell["id"] for cell in again["cells"]] == [cell["id"] for cell in first["cells"]]


# -- execution


@pytest.mark.timeout(2 * TEST_TIMEOUT)
async def test_two_clients_see_the_outputs_of_a_server_side_execution(
    jp_fetch,
    pending_kernel_is_ready,  # noqa: F811
    write_notebook,
    open_session,
    connect,
    service,
):
    snippet = "for i in range(300):\n    print(i, flush=True)\n'done'"
    notebook = nbformat.v4.new_notebook(cells=[nbformat.v4.new_code_cell(snippet, id="run")])
    target = write_notebook(notebook)
    room_id = (await open_session())["roomId"]
    response = await jp_fetch(
        "api", "kernels", method="POST", body=json.dumps({"name": NATIVE_KERNEL_NAME})
    )
    kernel = json.loads(response.body.decode())
    await pending_kernel_is_ready(kernel["id"])

    async with connect(room_id) as first, connect(room_id) as second:
        changes = []
        model = NotebookModel(first.doc)
        subscription = model.observe(lambda change: changes.append(change.local))
        room = service.server.get_room("notebook", room_id)
        updates = []
        counting = room.doc.subscribe_local_update(lambda update: (updates.append(1), True)[1])

        response = await wait_for_request(
            jp_fetch,
            "api",
            "kernels",
            kernel["id"],
            "execute",
            method="POST",
            body=json.dumps({"code": snippet, "metadata": {"cell_id": "run", "document_id": room_id}}),
            timeout=2 * TEST_TIMEOUT,
        )
        assert response.code == 200
        # The request answers one output per kernel message; the room holds
        # the stream as one output.
        emitted = json.loads(json.loads(response.body)["outputs"])
        printed = "".join(f"{i}\n" for i in range(300))
        assert "".join(output["text"] for output in emitted[:-1]) == printed
        expected = [{"output_type": "stream", "name": "stdout", "text": printed}, emitted[-1]]
        assert emitted[-1]["data"] == {"text/plain": "'done'"}

        for client in (first, second):
            seen = NotebookModel(client.doc)
            await eventually(lambda seen=seen: seen.get_execution_count("run") == 1)
            assert seen.get_outputs("run") == expected
            assert seen.get_execution_state("run") == "idle"
            assert "jupyter_server_nbmodel" not in seen.get_cell_metadata("run")

        # Everything came from the room, and in far fewer updates than the
        # kernel sent messages.
        assert changes and not any(changes)
        assert len(updates) < 100
        subscription.unsubscribe()
        counting.unsubscribe()

        def saved():
            return "'done'" in target.read_text() and '"299\\n"' in target.read_text()

        await eventually(saved)

    response = await jp_fetch("api", "kernels", kernel["id"], method="DELETE")
    assert response.code == 204
    await asyncio.sleep(1)
