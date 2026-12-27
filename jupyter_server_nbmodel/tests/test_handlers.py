# Copyright (c) 2024-2025 Datalayer, Inc.
#
# Distributed under the terms of the Modified BSD License.

import asyncio
import datetime
import json
import re

import nbformat
import pytest
from jupyter_client.asynchronous.client import AsyncKernelClient
from jupyter_client.kernelspec import NATIVE_KERNEL_NAME

from jupyter_server_nbmodel.actions import kernel_worker
from jupyter_server_nbmodel.models import PendingInput

TEST_TIMEOUT = 15

SLEEP = 0.25


REQUEST_REGEX = re.compile(r"^/api/kernels/\w+-\w+-\w+-\w+-\w+/requests/\w+-\w+-\w+-\w+-\w+$")
ANSI_REGEX = re.compile("\x1b\\[(.*?)([@-~])")


def strip_ansi(text: str):
    return ANSI_REGEX.sub("", text)


async def _wait_request(fetch, endpoint: str, timeout: float = TEST_TIMEOUT):
    """Poll periodically to fetch the execution request result."""
    start_time = datetime.datetime.now()
    elapsed = 0.0
    while elapsed < 0.9 * timeout:
        await asyncio.sleep(SLEEP)
        response = await fetch(endpoint, raise_error=False)
        if response.code >= 400:
            response.rethrow()
        if response.code != 202:
            return response

        elapsed = (datetime.datetime.now() - start_time).total_seconds()

    raise TimeoutError(f"Request {endpoint} timed out ({elapsed}s).")


async def wait_for_request(fetch, *args, timeout: float = TEST_TIMEOUT, **kwargs):
    """Wait for execution request."""
    r = await fetch(*args, **kwargs)
    assert r.code == 202
    location = r.headers["Location"]
    assert REQUEST_REGEX.match(location) is not None

    ans = await _wait_request(fetch, location, timeout=timeout)
    return ans


async def wait_for_request_with_retry(
    fetch,
    *args,
    timeout: float = TEST_TIMEOUT,
    retries: int = 0,
    **kwargs,
):
    """Wait for execution request with bounded retries on polling timeout."""
    for attempt in range(retries + 1):
        try:
            return await wait_for_request(fetch, *args, timeout=timeout, **kwargs)
        except TimeoutError:
            if attempt == retries:
                raise


@pytest.fixture()
def pending_kernel_is_ready(jp_serverapp):
    async def _(kernel_id, ready=None):
        km = jp_serverapp.kernel_manager
        if getattr(km, "use_pending_kernels", False):
            kernel = km.get_kernel(kernel_id)
            if getattr(kernel, "ready", None):
                new_ready = kernel.ready
                # Make sure we get a new ready promise (for a restart)
                while new_ready == ready:
                    await asyncio.sleep(0.1)
                if not isinstance(new_ready, asyncio.Future):
                    new_ready = asyncio.wrap_future(new_ready)
                await new_ready
                return new_ready

    return _


BACKENDS = pytest.mark.parametrize("collaboration_backend", ["loro", "yjs"], indirect=True)


@pytest.fixture()
def rtc_test_notebook(jp_serverapp, jp_root_dir, jp_fetch, collaboration_backend, request):
    """Writes a notebook and opens its shared document in the collaboration
    backend of the test. Returns the document id."""

    async def _(notebook, path="test.ipynb"):
        nb_content = nbformat.writes(notebook, version=4)
        if collaboration_backend == "yjs":
            rtc_create_notebook = request.getfixturevalue("rtc_create_notebook")
            returned_path, _ = await rtc_create_notebook(path, nb_content, store=True)
            assert path == returned_path
            return get_document_id(jp_serverapp, "test.ipynb")
        jp_root_dir.joinpath(path).write_text(nb_content)
        response = await jp_fetch("api", "loro", "session", path, method="PUT", body="{}")
        return json.loads(response.body)["roomId"]

    return _


@pytest.fixture()
def read_shared_notebook(jp_serverapp, collaboration_backend):
    """Reads a notebook from its live shared document."""

    async def _(path="test.ipynb"):
        settings = jp_serverapp.web_app.settings
        if collaboration_backend == "yjs":
            document = await settings["jupyter_server_ydoc"].get_document(
                path=path, content_type="notebook", file_format="json", copy=False
            )
            return document.get()
        service = settings["nbmodel_loro_service"]
        room = service.server.get_room("notebook", service.find_room_id(path))
        return room.export_canonical()

    return _


def get_document_id(jp_serverapp, notebook_name):
    fim = jp_serverapp.web_app.settings["file_id_manager"]
    document_id = f"json:notebook:{fim.get_id(notebook_name)}"
    return document_id


@pytest.mark.timeout(TEST_TIMEOUT)
@pytest.mark.parametrize(
    "snippet,output",
    (
        (
            "print('hello buddy')",
            '{"output_type": "stream", "name": "stdout", "text": "hello buddy\\n"}',
        ),
    ),
)
async def test_post_execute_no_ycell(jp_fetch, pending_kernel_is_ready, snippet, output):
    r = await jp_fetch(
        "api", "kernels", method="POST", body=json.dumps({"name": NATIVE_KERNEL_NAME})
    )
    kernel = json.loads(r.body.decode())
    await pending_kernel_is_ready(kernel["id"])

    response = await wait_for_request(
        jp_fetch,
        "api",
        "kernels",
        kernel["id"],
        "execute",
        method="POST",
        body=json.dumps({"code": snippet}),
    )

    assert response.code == 200
    payload = json.loads(response.body)
    assert payload["status"] == "ok"
    assert payload["execution_count"] == 1
    assert json.loads(payload["outputs"]) == json.loads(f"[{output}]")

    response2 = await jp_fetch("api", "kernels", kernel["id"], method="DELETE")
    assert response2.code == 204

    await asyncio.sleep(1)


@BACKENDS
@pytest.mark.timeout(TEST_TIMEOUT)
async def test_pending_execute_returns_stream_outputs(
    jp_fetch,
    pending_kernel_is_ready,
    rtc_test_notebook,
    read_shared_notebook,
):
    """Pending request polling exposes output before execution completes."""
    # The cell prints, then stays busy long enough to be caught at it.
    #
    # The two numbers here and in the polling loop below are a window, not a
    # duration: the stream is observable between the first print and the end
    # of the sleep, and the test has to look inside it. Tightened to a second,
    # a loaded machine spent that second merely starting the kernel, saw no
    # output yet, and failed a race rather than a behaviour.
    snippet = (
        "import time\n"
        "print('streamed before completion', flush=True)\n"
        "time.sleep(5)\n"
        "print('completed', flush=True)"
    )
    notebook = nbformat.v4.new_notebook(cells=[nbformat.v4.new_code_cell(source=snippet)])
    document_id = await rtc_test_notebook(notebook)
    cell_id = notebook["cells"][0]["id"]
    response = await jp_fetch(
        "api", "kernels", method="POST", body=json.dumps({"name": NATIVE_KERNEL_NAME})
    )
    kernel = json.loads(response.body.decode())
    await pending_kernel_is_ready(kernel["id"])

    response = await jp_fetch(
        "api",
        "kernels",
        kernel["id"],
        "execute",
        method="POST",
        body=json.dumps(
            {
                "code": snippet,
                "metadata": {
                    "cell_id": cell_id,
                    "document_id": document_id,
                    "document_path": "test.ipynb",
                },
            }
        ),
    )
    assert response.code == 202
    location = response.headers["Location"]
    accepted = json.loads(response.body)
    request_id = location.rsplit("/", 1)[-1]
    assert accepted == {
        "request_id": request_id,
        "kernel_id": kernel["id"],
        "cell_id": cell_id,
        "document_path": "test.ipynb",
        "pending": True,
        "request_status": "queued",
        "request_url": location,
        "outputs": "[]",
    }

    pending_outputs = []
    # Up to four seconds, against the five the cell stays busy: long enough
    # for a slow kernel to start, short enough that the execution is still
    # pending when the last poll is made. It stops at the first output, so
    # the usual run costs a fraction of that.
    for _ in range(40):
        await asyncio.sleep(0.1)
        response = await jp_fetch(location, raise_error=False)
        assert response.code == 202, "Execution completed before its stream was observed."
        payload = json.loads(response.body)
        assert payload["request_id"] == request_id
        assert payload["kernel_id"] == kernel["id"]
        assert payload["request_url"] == location
        assert payload["pending"] is True
        assert payload["request_status"] in {"queued", "running"}
        if "outputs" in payload:
            pending_outputs = json.loads(payload["outputs"])
        if pending_outputs:
            break

    assert pending_outputs == [
        {
            "output_type": "stream",
            "name": "stdout",
            "text": "streamed before completion\n",
        }
    ]
    response = await jp_fetch("api", "kernels", kernel["id"], "execute")
    assert response.code == 200
    active = json.loads(response.body)
    assert active["kernel_id"] == kernel["id"]
    assert active["requests"] == [
        {
            "request_id": request_id,
            "kernel_id": kernel["id"],
            "request_url": location,
            "cell_id": cell_id,
            "document_path": "test.ipynb",
            "pending": True,
            "request_status": "running",
            "outputs": json.dumps(pending_outputs),
        }
    ]
    document = await read_shared_notebook()
    assert document["cells"][0]["metadata"]["jupyter_server_nbmodel"] == {
        "requestId": request_id,
        "kernelId": kernel["id"],
        "requestUrl": location,
    }

    response = await _wait_request(jp_fetch, location)
    assert response.code == 200
    final_payload = json.loads(response.body)
    assert final_payload["request_id"] == request_id
    assert final_payload["kernel_id"] == kernel["id"]
    assert final_payload["request_url"] == location
    assert final_payload["pending"] is False
    assert final_payload["request_status"] == "complete"
    final_outputs = json.loads(final_payload["outputs"])
    assert "".join(output["text"] for output in final_outputs) == (
        "streamed before completion\ncompleted\n"
    )
    document = await read_shared_notebook()
    assert "jupyter_server_nbmodel" not in document["cells"][0]["metadata"]
    # The shared document holds what the request answered.
    assert "".join(output["text"] for output in document["cells"][0]["outputs"]) == (
        "streamed before completion\ncompleted\n"
    )

    response = await jp_fetch("api", "kernels", kernel["id"], method="DELETE")
    assert response.code == 204
    await asyncio.sleep(1)


@BACKENDS
@pytest.mark.timeout(2 * TEST_TIMEOUT)
@pytest.mark.parametrize(
    "snippet,output",
    (
        (
            "print('hello buddy')",
            '{"output_type": "stream", "name": "stdout", "text": "hello buddy\\n"}',
        ),
        ("a = 1", ""),
        (
            """from IPython.display import HTML
HTML('<p><b>Jupyter</b> rocks.</p>')""",
            '{"output_type": "execute_result", "metadata": {}, "data": {"text/plain": "<IPython.core.display.HTML object>", "text/html": "<p><b>Jupyter</b> rocks.</p>"}, "execution_count": 1}',  # noqa: E501
        ),
        (
            "display('a'); print('b')",
            (
                '{"output_type": "display_data", "metadata": {}, "data": {"text/plain": "\'a\'"}}'
                ', {"output_type": "stream", "name": "stdout", "text": "b\\n"}'
            ),
        ),
    ),
)
async def test_post_execute_with_ycell(
    jp_fetch, pending_kernel_is_ready, snippet, output, rtc_test_notebook, read_shared_notebook
):
    r = await jp_fetch(
        "api", "kernels", method="POST", body=json.dumps({"name": NATIVE_KERNEL_NAME})
    )
    kernel = json.loads(r.body.decode())
    await pending_kernel_is_ready(kernel["id"])

    nb = nbformat.v4.new_notebook(
        cells=[
            nbformat.v4.new_code_cell(source=snippet),
            nbformat.v4.new_code_cell(source="not_executed = True"),
        ]
    )
    document_id = await rtc_test_notebook(nb)
    cell_id = nb["cells"][0]["id"]

    response = await wait_for_request_with_retry(
        jp_fetch,
        "api",
        "kernels",
        kernel["id"],
        "execute",
        timeout=2 * TEST_TIMEOUT,
        retries=1,
        method="POST",
        body=json.dumps(
            {
                "code": snippet,
                "metadata": {
                    "cell_id": cell_id,
                    # A restored notebook can retain a room ID from before the
                    # server restart. The path must select the active room.
                    "document_id": f"{document_id}-stale",
                    "document_path": "test.ipynb",
                },
            }
        ),
    )

    assert response.code == 200
    payload = json.loads(response.body)
    assert payload["status"] == "ok"
    assert payload["execution_count"] == 1
    assert json.loads(payload["outputs"]) == json.loads(f"[{output}]")
    # The shared document holds the same outputs, whatever the backend.
    cell, other_cell = (await read_shared_notebook())["cells"]
    assert cell["outputs"] == json.loads(f"[{output}]")
    assert cell["execution_count"] == 1
    # The notebook has no signature: only the executed cell becomes trusted.
    assert cell["metadata"]["trusted"] is True
    assert other_cell["metadata"]["trusted"] is False

    response2 = await jp_fetch("api", "kernels", kernel["id"], method="DELETE")
    assert response2.code == 204

    await asyncio.sleep(1)


@pytest.mark.timeout(TEST_TIMEOUT)
@pytest.mark.parametrize(
    "snippet,output",
    (
        (
            "1 / 0",
            {
                "output_type": "error",
                "ename": "ZeroDivisionError",
                "evalue": "division by zero",
                "traceback": [
                    "---------------------------------------------------------------------------",
                    "ZeroDivisionError                         Traceback (most recent call last)",
                    "Cell In[1], line 1\n----> 1 1 / 0\n",
                    "ZeroDivisionError: division by zero",
                ],
            },
        ),
    ),
)
async def test_post_erroneous_execute(jp_fetch, pending_kernel_is_ready, snippet, output):
    # Start the first kernel
    r = await jp_fetch(
        "api", "kernels", method="POST", body=json.dumps({"name": NATIVE_KERNEL_NAME})
    )
    kernel = json.loads(r.body.decode())
    await pending_kernel_is_ready(kernel["id"])

    response = await wait_for_request(
        jp_fetch,
        "api",
        "kernels",
        kernel["id"],
        "execute",
        method="POST",
        body=json.dumps({"code": snippet}),
    )

    assert response.code == 200
    payload = json.loads(response.body)
    outputs = payload["outputs"]
    assert payload["status"] == "error"
    assert payload["execution_count"] == 1
    assert payload["pending"] is False
    assert payload["request_status"] == "complete"
    outputs = json.loads(outputs)
    for output in outputs:
        output["traceback"] = [strip_ansi(line) for line in output["traceback"]]

    assert outputs == [output]

    response2 = await jp_fetch("api", "kernels", kernel["id"], method="DELETE")
    assert response2.code == 204

    await asyncio.sleep(1)


@pytest.mark.asyncio
async def test_kernel_worker_reports_error(monkeypatch):
    # Patch _execute_snippet to raise an error
    async def fake_execute(client, resolver, snippet, metadata, stdin_hook, progress=None, **kwargs):
        raise RuntimeError("simulated failure")

    monkeypatch.setattr(
        "jupyter_server_nbmodel.actions._execute_snippet",
        fake_execute,
    )

    queue = asyncio.Queue()
    results = {}
    pending_input = PendingInput()

    uid = "test-uid"
    snippet = "print('won't run')"
    metadata = {"foo": "bar"}
    await queue.put((uid, snippet, metadata))

    client = AsyncKernelClient()
    resolver = None

    worker_task = asyncio.create_task(
        kernel_worker("kernel-id", client, resolver, queue, results, pending_input)
    )

    await asyncio.sleep(0.05)

    # The worker will hit RuntimeError
    with pytest.raises(RuntimeError) as excinfo:
        await worker_task

    assert "simulated failure" in str(excinfo.value)

    assert uid in results, "kernel_worker should have recorded an entry for our uid"
    assert isinstance(results[uid], dict)
    assert "error" in results[uid], f"Expected an 'error' key in results[{uid!r}]"
    assert "simulated failure" in results[uid]["error"]


@BACKENDS
@pytest.mark.timeout(TEST_TIMEOUT)
async def test_execution_timing_metadata(
    jp_root_dir,
    jp_fetch,
    pending_kernel_is_ready,
    rtc_test_notebook,
    read_shared_notebook,
):
    snippet = "a = 1"
    nb = nbformat.v4.new_notebook(
        cells=[nbformat.v4.new_code_cell(source=snippet, execution_count=1)]
    )
    path = "test.ipynb"
    document_id = await rtc_test_notebook(nb, path=path)
    cell_id = nb["cells"][0]["id"]

    r = await jp_fetch(
        "api", "kernels", method="POST", body=json.dumps({"name": NATIVE_KERNEL_NAME})
    )
    kernel = json.loads(r.body.decode())
    await pending_kernel_is_ready(kernel["id"])

    response = await wait_for_request(
        jp_fetch,
        "api",
        "kernels",
        kernel["id"],
        "execute",
        method="POST",
        body=json.dumps(
            {
                "code": snippet,
                "metadata": {"cell_id": cell_id, "document_id": document_id, "record_timing": True},
            }
        ),
    )
    assert response.code == 200

    cell_data = (await read_shared_notebook(path))["cells"][0]
    assert "execution" in cell_data["metadata"], "'execution' does not exist in 'metadata'"

    # Assert that start and end time exist in 'execution'
    execution = cell_data["metadata"]["execution"]
    assert "shell.execute_reply.started" in execution, (
        "'shell.execute_reply.started' does not exist in 'execution'"
    )
    assert "shell.execute_reply" in execution, "'shell.execute_reply' does not exist in 'execution'"

    started_time = execution["shell.execute_reply.started"]
    reply_time = execution["shell.execute_reply"]

    # Match jupyter_client UTC serialization (isoformat with Z).
    assert started_time.endswith("Z"), started_time
    assert reply_time.endswith("Z"), reply_time

    started_dt = datetime.datetime.fromisoformat(started_time.replace("Z", "+00:00"))
    reply_dt = datetime.datetime.fromisoformat(reply_time.replace("Z", "+00:00"))

    # Execution timestamps represent UTC and must retain an explicit timezone offset.
    assert started_dt.utcoffset() == datetime.timedelta(0)
    assert reply_dt.utcoffset() == datetime.timedelta(0)

    # Assert that reply_time is greater than started_time
    assert reply_dt > started_dt, "The reply time is not greater than the started time."
    response2 = await jp_fetch("api", "kernels", kernel["id"], method="DELETE")
    assert response2.code == 204
    await asyncio.sleep(1)


@pytest.mark.timeout(TEST_TIMEOUT)
async def test_post_input_execute(jp_fetch, pending_kernel_is_ready):
    # Start the first kernel
    r = await jp_fetch(
        "api", "kernels", method="POST", body=json.dumps({"name": NATIVE_KERNEL_NAME})
    )
    kernel = json.loads(r.body.decode())
    await pending_kernel_is_ready(kernel["id"])

    response = await jp_fetch(
        "api",
        "kernels",
        kernel["id"],
        "execute",
        method="POST",
        body=json.dumps({"code": "input('Age:')"}),
    )
    assert response.code == 202
    location = response.headers["Location"]

    response2 = await _wait_request(jp_fetch, location)

    assert response2.code == 300
    payload = json.loads(response2.body)
    assert "parent_header" in payload
    assert payload["input_request"] == {"prompt": "Age:", "password": False}

    response3 = await jp_fetch(
        "api", "kernels", kernel["id"], "input", method="POST", body=json.dumps({"input": "42"})
    )
    assert response3.code == 201

    response4 = await _wait_request(jp_fetch, location)
    assert response4.code == 200
    payload2 = json.loads(response4.body)
    assert payload2["status"] == "ok"
    assert payload2["execution_count"] == 1
    assert payload2["pending"] is False
    assert payload2["request_status"] == "complete"
    assert json.loads(payload2["outputs"]) == [
        {
            "output_type": "execute_result",
            "metadata": {},
            "data": {"text/plain": "'42'"},
            "execution_count": 1,
        }
    ]

    r2 = await jp_fetch("api", "kernels", kernel["id"], method="DELETE")
    assert r2.code == 204

    await asyncio.sleep(1)


@pytest.mark.timeout(TEST_TIMEOUT)
async def test_cancel_execute_interrupts_the_run(jp_fetch, pending_kernel_is_ready):
    """DELETE on a pending request interrupts the kernel and ends the run.

    A cancelled wait must also stop the work: without the interrupt the cell
    keeps running and its outputs keep landing in the document after the
    caller has given up. The interrupted cell's reply is an error, which the
    runtime records as this request's terminal result, so the next poll ends
    with 500 rather than staying pending — and the kernel is left alive.
    """
    r = await jp_fetch(
        "api", "kernels", method="POST", body=json.dumps({"name": NATIVE_KERNEL_NAME})
    )
    kernel = json.loads(r.body.decode())
    await pending_kernel_is_ready(kernel["id"])

    response = await jp_fetch(
        "api",
        "kernels",
        kernel["id"],
        "execute",
        method="POST",
        body=json.dumps({"code": "import time\ntime.sleep(30)\nprint('end')\n"}),
    )
    assert response.code == 202
    location = response.headers["Location"]

    # Wait until the cell is actually running, so the interrupt has something
    # to stop rather than racing the worker that has not started it yet.
    for _ in range(int(TEST_TIMEOUT / SLEEP)):
        poll = await jp_fetch(location, raise_error=False)
        if poll.code == 202 and json.loads(poll.body).get("request_status") == "running":
            break
        await asyncio.sleep(SLEEP)
    else:
        raise TimeoutError("Execution never started running.")

    cancel = await jp_fetch(location, method="DELETE")
    assert cancel.code == 204

    # The run ends with an error rather than staying pending or completing.
    for _ in range(int(TEST_TIMEOUT / SLEEP)):
        poll = await jp_fetch(location, raise_error=False)
        if poll.code != 202:
            break
        await asyncio.sleep(SLEEP)
    else:
        raise TimeoutError("Interrupted request never reached a terminal state.")

    # A cancelled run ends like any cell error: HTTP 200 carrying an error
    # status (the interrupt is a KeyboardInterrupt raised *in the kernel*, not
    # a server-side failure, so it is not a 500), with the interrupt recorded
    # as the cell's output.
    assert poll.code == 200
    payload = json.loads(poll.body)
    assert payload["status"] == "error"
    assert payload["pending"] is False
    assert payload["request_status"] == "complete"
    outputs = json.loads(payload["outputs"])
    assert any(
        o.get("output_type") == "error" and o.get("ename") == "KeyboardInterrupt"
        for o in outputs
    ), outputs

    # The kernel survived the interrupt and runs the next request.
    after = await wait_for_request(
        jp_fetch,
        "api",
        "kernels",
        kernel["id"],
        "execute",
        method="POST",
        body=json.dumps({"code": "1 + 1"}),
    )
    assert after.code == 200
    assert json.loads(after.body)["status"] == "ok"

    r2 = await jp_fetch("api", "kernels", kernel["id"], method="DELETE")
    assert r2.code == 204
    await asyncio.sleep(1)


@pytest.mark.timeout(TEST_TIMEOUT)
async def test_cancel_unknown_request_is_not_found(jp_fetch, pending_kernel_is_ready):
    """A DELETE naming a request the kernel never had is a 404, not a silent
    interrupt of whatever else the kernel is running."""
    import uuid

    r = await jp_fetch(
        "api", "kernels", method="POST", body=json.dumps({"name": NATIVE_KERNEL_NAME})
    )
    kernel = json.loads(r.body.decode())
    await pending_kernel_is_ready(kernel["id"])

    response = await jp_fetch(
        "api",
        "kernels",
        kernel["id"],
        "requests",
        str(uuid.uuid4()),
        method="DELETE",
        raise_error=False,
    )
    assert response.code == 404

    r2 = await jp_fetch("api", "kernels", kernel["id"], method="DELETE")
    assert r2.code == 204
    await asyncio.sleep(1)
