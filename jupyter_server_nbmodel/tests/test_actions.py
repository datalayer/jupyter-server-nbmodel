"""Unit tests for execution actions."""

import asyncio
import time

import pytest

from jupyter_server_nbmodel.actions import (
    ExecuteReplyTimeoutError,
    _apply_terminal_controls,
    _execute_interactive,
    _execute_snippet,
    _output_hook,
    _StreamState,
    dedup_task_queue,
)


def _stream_message(text: str, name: str = "stdout") -> dict:
    return {
        "header": {"msg_type": "stream"},
        "content": {"name": name, "text": text},
    }


class _YjsCell:
    """A code cell of a Yjs document, with what a test does to it as the
    browser would."""

    def __init__(self) -> None:
        from pycrdt import Array, Doc, Map

        from jupyter_server_nbmodel.resolver import YCellHandle

        self.doc = Doc()
        self.ycell = self.doc.get("cell", type=Map)
        self.ycell["outputs"] = Array()
        self.ycell["metadata"] = Map()
        self.ycell["execution_count"] = None
        self.handle = YCellHandle(self.ycell, "cell-1", "doc-1")
        self.updates = 0
        self.doc.observe(self._count)

    def _count(self, event) -> None:
        self.updates += 1

    def flush(self) -> None:
        pass

    def outputs(self) -> list:
        return self.ycell["outputs"].to_py()

    def stream_is_shared_text(self) -> bool:
        from pycrdt import Text

        return isinstance(self.ycell["outputs"][0]["text"], Text)

    def cell(self) -> dict:
        return self.ycell.to_py()

    def browser_append(self, text: str) -> None:
        shared_text = self.ycell["outputs"][0]["text"]
        shared_text += text

    def reloaded(self) -> "_YjsCell":
        """The same cell in another replica of the document."""
        from pycrdt import Map

        from jupyter_server_nbmodel.resolver import YCellHandle

        other = _YjsCell.__new__(_YjsCell)
        from pycrdt import Doc

        other.doc = Doc()
        other.doc.apply_update(self.doc.get_update())
        other.ycell = other.doc.get("cell", type=Map)
        other.handle = YCellHandle(other.ycell, "cell-1", "doc-1")
        other.updates = 0
        return other

    def pull(self, other: "_YjsCell") -> None:
        self.doc.apply_update(other.doc.get_update(self.doc.get_state()))


class _LoroCell:
    """A code cell of a Loro notebook room."""

    def __init__(self, room=None) -> None:
        from loro_sync.rooms import MemoryStore
        from nbmodel import NotebookModel

        from jupyter_server_nbmodel.loro_service import LoroCellHandle, NotebookRoomServer

        if room is None:
            self.server = NotebookRoomServer(MemoryStore())
            self.server.rooms[("notebook", "doc-1")] = room = _room(self.server)
        self.room = room
        self.writer = room.server.writer(room)
        model = self.writer.model
        if "cell-1" not in model.cell_ids():
            model.insert_cell(None, "", cell_id="cell-1")
            self.writer.flush()
        node = model.tree.children(model.root_id)[model.index_of("cell-1")]
        self.handle = LoroCellHandle(room.server, self.writer, node, "cell-1")
        # A client's view of the room, as the browser's.
        self.browser = NotebookModel(room.doc, origin="browser")
        self.updates = 0
        self._subscription = room.doc.subscribe_local_update(self._count)

    def _count(self, update: bytes) -> bool:
        self.updates += 1
        return True

    def flush(self) -> None:
        self.writer.flush()

    def outputs(self) -> list:
        return self.browser.get_outputs("cell-1")

    def stream_is_shared_text(self) -> bool:
        return isinstance(self.browser.get_stream_text("cell-1", 0), str)

    def cell(self) -> dict:
        cell = self.browser.get_cell("cell-1")
        cell["execution_state"] = self.browser.get_execution_state("cell-1")
        return cell

    def browser_append(self, text: str) -> None:
        self.browser.append_stream_text("cell-1", 0, text)

    def reloaded(self) -> "_LoroCell":
        from loro import ExportMode, LoroDoc

        self.flush()
        doc = LoroDoc()
        doc.import_(self.room.doc.export(ExportMode.Snapshot()))
        server = self.room.server
        return _LoroCell(_room(server, doc))

    def pull(self, other: "_LoroCell") -> None:
        from loro import ExportMode

        other.flush()
        self.room.doc.import_(other.room.doc.export(ExportMode.Updates(self.room.doc.oplog_vv)))


def _room(server, doc=None):
    from loro import LoroDoc
    from loro_sync.rooms import Room

    handler = server.handlers["notebook"]
    if doc is None:
        doc = LoroDoc()
        handler.seed(doc)
        doc.commit()
    return Room(server, "notebook", "doc-1", handler, doc)


@pytest.fixture(params=["loro", "yjs"])
def make_shared_cell(request):
    """Makes a code cell in a shared document of each collaboration backend
    (once the event loop runs: a Loro room needs it)."""
    return _LoroCell if request.param == "loro" else _YjsCell


async def test_output_hook_preserves_stream_newlines(make_shared_cell) -> None:
    """Merged stream chunks retain separators when the notebook is reloaded."""
    shared_cell = make_shared_cell()
    emitted = []
    state = _StreamState()

    _output_hook(emitted, shared_cell.handle, state, _stream_message("1\n"))
    _output_hook(emitted, shared_cell.handle, state, _stream_message("2\n"))

    assert shared_cell.outputs() == [{"output_type": "stream", "name": "stdout", "text": "1\n2\n"}]
    assert shared_cell.stream_is_shared_text()


async def test_output_hook_appends_to_reloaded_stream_text(make_shared_cell) -> None:
    """A stream loaded as collaborative text remains writable after reload."""
    shared_cell = make_shared_cell()
    emitted = []
    state = _StreamState()
    _output_hook(emitted, shared_cell.handle, state, _stream_message("before reload\n"))

    reloaded = shared_cell.reloaded()
    _output_hook(emitted, reloaded.handle, state, _stream_message("after reload\n"))
    shared_cell.pull(reloaded)

    assert reloaded.outputs()[0]["text"] == "before reload\nafter reload\n"
    assert shared_cell.outputs()[0]["text"] == "before reload\nafter reload\n"
    assert len(shared_cell.outputs()) == 1


async def test_output_hook_does_not_append_browser_snapshot_twice(make_shared_cell) -> None:
    """A snapshot already inserted by polling remains unchanged by the hook."""
    shared_cell = make_shared_cell()
    emitted = []
    state = _StreamState()

    _output_hook(emitted, shared_cell.handle, state, _stream_message("1\n"))
    # Simulate the browser fallback applying the next accumulated snapshot
    # before the matching collaborative hook is integrated locally.
    shared_cell.browser_append("2\n")
    _output_hook(emitted, shared_cell.handle, state, _stream_message("2\n"))

    assert len(shared_cell.outputs()) == 1
    assert shared_cell.outputs()[0]["text"] == "1\n2\n"


@pytest.mark.parametrize(
    ("initial", "expected"),
    [("abc", "ab"), ("a", ""), ("aa", "a"), ("ébc", "éb"), ("a\r\nb", "a\n"), ("😀é😀", "😀é")],
)
async def test_output_hook_persists_split_backspace(
    make_shared_cell, initial: str, expected: str
) -> None:
    """A backspace in a later chunk also shortens the shared stream."""
    shared_cell = make_shared_cell()
    emitted = []
    state = _StreamState()

    _output_hook(emitted, shared_cell.handle, state, _stream_message(initial))
    _output_hook(emitted, shared_cell.handle, state, _stream_message("\b"))

    assert len(shared_cell.outputs()) == 1
    assert state.text == shared_cell.outputs()[0]["text"] == expected


async def test_output_hook_preserves_newer_browser_snapshot_after_backspace(make_shared_cell) -> None:
    """A backspace leaves a longer snapshot already written by the browser intact."""
    shared_cell = make_shared_cell()
    emitted = []
    state = _StreamState()

    _output_hook(emitted, shared_cell.handle, state, _stream_message("abc"))
    shared_cell.browser_append("d")
    _output_hook(emitted, shared_cell.handle, state, _stream_message("\b"))

    assert state.text == "ab"
    assert shared_cell.outputs()[0]["text"] == "abcd"


def test_apply_terminal_controls_backspace_and_carriage_return() -> None:
    """Terminal control processing with ``\\b`` and ``\\r`` across messages.

    Simulates::

        print('1110\\b', end='', flush=True)  # "111" (backspace deletes '0')
        print('11', end='', flush=True)       # "11111"
        print('\\r2 ', end='', flush=True)    # "2 111" (CR + overwrite)
        print('3', end='', flush=True)        # "2 311"
        print('4')                            # "2 341\\n"
    """
    text, cursor = _apply_terminal_controls("", "1110\b", 0)
    assert (text, cursor) == ("111", 3)

    text, cursor = _apply_terminal_controls(text, "11", cursor)
    assert (text, cursor) == ("11111", 5)

    text, cursor = _apply_terminal_controls(text, "\r2 ", cursor)
    assert (text, cursor) == ("2 111", 2)

    text, cursor = _apply_terminal_controls(text, "3", cursor)
    assert (text, cursor) == ("2 311", 3)

    text, cursor = _apply_terminal_controls(text, "4\n", cursor)
    assert (text, cursor) == ("2 341\n", 6)


def test_apply_terminal_controls_carriage_return_stays_on_its_line() -> None:
    """A carriage return returns to the start of the line, not of the text.

    And it overwrites that line rather than clearing it, so what the shorter
    new text does not reach stays — the trailing ``d`` of ``second`` here.
    """
    text, cursor = _apply_terminal_controls("", "first\nsecond\rthird", 0)
    assert (text, cursor) == ("first\nthirdd", 11)


def test_apply_terminal_controls_resumes_a_pending_control_character() -> None:
    """Text ending in ``\\r`` or ``\\b`` carries the cursor of whoever stored it.

    The hook never leaves one there, but a notebook saved mid-stream and the
    HTTP snapshot the browser applies both can, and the cursor does not travel
    with the text.
    """
    text, cursor = _apply_terminal_controls("100%\r", "done", len("100%\r"))
    assert (text, cursor) == ("done", 4)

    text, cursor = _apply_terminal_controls("ab\b", "c", len("ab\b"))
    assert (text, cursor) == ("ac", 2)

    # The line it returns to is the last one, not the first: resuming at the
    # start of the text would have written "third" over "first".
    text, cursor = _apply_terminal_controls("first\nsecond\r", "third", len("first\nsecond\r"))
    assert (text, cursor) == ("first\nthirdd", 11)


async def test_output_hook_overwrites_a_progress_line_in_place(make_shared_cell) -> None:
    """A progress bar rewrites its line instead of adding one per update.

    This is https://github.com/datalayer/jupyter-server-nbmodel/issues/39: a
    ``tqdm`` bar arrives as one stream message per update, each starting with a
    carriage return.
    """
    shared_cell = make_shared_cell()
    emitted = []
    state = _StreamState()

    _output_hook(emitted, shared_cell.handle, state, _stream_message("\r 10%|#         | 10/100"))
    _output_hook(emitted, shared_cell.handle, state, _stream_message("\r 50%|#####     | 50/100"))
    _output_hook(emitted, shared_cell.handle, state, _stream_message("\r100%|##########| 100/100"))

    assert len(shared_cell.outputs()) == 1
    assert shared_cell.outputs()[0]["text"] == "100%|##########| 100/100"


async def test_output_hook_keeps_the_stream_of_a_resumed_execution(make_shared_cell) -> None:
    """A cell already carrying the stream is continued, not duplicated."""
    shared_cell = make_shared_cell()
    emitted = []

    _output_hook(emitted, shared_cell.handle, _StreamState(), _stream_message("first\n"))
    # A second execution hook, with no memory of what the cell already shows.
    _output_hook(emitted, shared_cell.handle, _StreamState(), _stream_message("second\n"))

    assert len(shared_cell.outputs()) == 1
    assert shared_cell.outputs()[0]["text"] == "first\nsecond\n"


async def test_clear_output_waits_for_the_next_output(make_shared_cell) -> None:
    shared_cell = make_shared_cell()
    emitted = []
    state = _StreamState()

    _output_hook(emitted, shared_cell.handle, state, _stream_message("first\n"))
    _output_hook(
        emitted,
        shared_cell.handle,
        state,
        {"header": {"msg_type": "clear_output"}, "content": {"wait": True}},
    )
    _output_hook(emitted, shared_cell.handle, state, {"header": {"msg_type": "status"}})
    assert [output["text"] for output in emitted] == ["first\n"]
    assert shared_cell.outputs() == emitted

    _output_hook(emitted, shared_cell.handle, state, _stream_message("second\n"))
    _output_hook(emitted, shared_cell.handle, state, _stream_message("third\n"))
    assert [output["text"] for output in emitted] == ["second\n", "third\n"]
    assert shared_cell.outputs() == [
        {"output_type": "stream", "name": "stdout", "text": "second\nthird\n"}
    ]


async def test_output_hook_writes_every_kind_of_output(make_shared_cell) -> None:
    """Streams of two names, a result, an error, then a clear."""
    shared_cell = make_shared_cell()
    emitted = []
    state = _StreamState()
    result = {
        "header": {"msg_type": "execute_result"},
        "content": {"data": {"text/plain": "2"}, "metadata": {}, "execution_count": 3},
    }
    error = {
        "header": {"msg_type": "error"},
        "content": {"ename": "ValueError", "evalue": "no", "traceback": ["line 1", "line 2"]},
    }

    _output_hook(emitted, shared_cell.handle, state, _stream_message("out\n"))
    _output_hook(emitted, shared_cell.handle, state, _stream_message("err\n", "stderr"))
    _output_hook(emitted, shared_cell.handle, state, _stream_message("out again\n"))
    _output_hook(emitted, shared_cell.handle, state, result)
    # The same result again, as the browser's reconciliation may have written it.
    _output_hook(emitted, shared_cell.handle, state, result)
    _output_hook(emitted, shared_cell.handle, state, error)

    assert shared_cell.outputs() == [
        {"output_type": "stream", "name": "stdout", "text": "out\n"},
        {"output_type": "stream", "name": "stderr", "text": "err\n"},
        {"output_type": "stream", "name": "stdout", "text": "out again\n"},
        {
            "output_type": "execute_result",
            "data": {"text/plain": "2"},
            "metadata": {},
            "execution_count": 3,
        },
        {
            "output_type": "error",
            "ename": "ValueError",
            "evalue": "no",
            "traceback": ["line 1", "line 2"],
        },
    ]

    _output_hook(
        emitted, shared_cell.handle, state, {"header": {"msg_type": "clear_output"}, "content": {}}
    )

    assert shared_cell.outputs() == []
    assert emitted == []


class _PrintingClient:
    """A kernel client that prints `chunks` and replies."""

    allow_stdin = False

    def __init__(self, chunks: list[str]):
        self.chunks = chunks

    async def execute_interactive(self, code, output_hook, stdin_hook):
        for chunk in self.chunks:
            output_hook(_stream_message(chunk))
        return {"content": {"status": "ok", "execution_count": 7}}


class _OneCellResolver:
    def __init__(self, handle):
        self.handle = handle
        self.asked = []

    async def get_cell(self, cell_id, *, document_id=None, path=None):
        self.asked.append((cell_id, document_id, path))
        return self.handle


async def test_execute_snippet_writes_the_cell_through_its_handle(make_shared_cell) -> None:
    """An execution resets the cell, streams into it and ends it idle."""
    shared_cell = make_shared_cell()
    resolver = _OneCellResolver(shared_cell.handle)
    metadata = {
        "cell_id": "cell-1",
        "document_id": "doc-1",
        "request_id": "request-1",
        "kernel_id": "kernel-1",
        "record_timing": True,
    }
    _output_hook([], shared_cell.handle, _StreamState(), _stream_message("left by an older run"))

    result = await _execute_snippet(
        _PrintingClient(["a\n", "é😀\n", "b"]), resolver, "code", metadata, None
    )

    assert resolver.asked == [("cell-1", "doc-1", None)]
    assert result["status"] == "ok"
    assert result["execution_count"] == 7
    cell = shared_cell.cell()
    assert cell["outputs"] == [{"output_type": "stream", "name": "stdout", "text": "a\né😀\nb"}]
    assert cell["execution_count"] == 7
    assert cell["execution_state"] == "idle"
    assert "jupyter_server_nbmodel" not in cell["metadata"]
    assert set(cell["metadata"]["execution"]) == {
        "shell.execute_reply.started",
        "iopub.execute_input",
        "shell.execute_reply",
    }


async def test_execute_snippet_trusts_the_cell_before_its_outputs(make_shared_cell) -> None:
    """An output is rendered as it arrives: the cell has to be trusted by then."""
    shared_cell = make_shared_cell()
    trusted = []

    class Client:
        allow_stdin = False

        async def execute_interactive(self, code, output_hook, stdin_hook):
            trusted.append(shared_cell.cell()["metadata"].get("trusted"))
            return {"content": {"status": "ok", "execution_count": 1}}

    await _execute_snippet(
        Client(),
        _OneCellResolver(shared_cell.handle),
        "code",
        {"cell_id": "cell-1", "document_id": "doc-1"},
        None,
    )

    assert trusted == [True]


async def test_loro_stream_chunks_travel_as_few_updates() -> None:
    """A fast stream makes a handful of Loro updates, not one per chunk."""
    cell = _LoroCell()
    resolver = _OneCellResolver(cell.handle)
    chunks = [f"line {index}\n" for index in range(1000)]
    before = cell.updates

    await _execute_snippet(
        _PrintingClient(chunks), resolver, "code", {"cell_id": "cell-1", "document_id": "doc-1"}, None
    )

    assert cell.outputs()[0]["text"] == "".join(chunks)
    # The reset of the cell, the stream, the end of the execution.
    assert cell.updates - before <= 3


async def test_loro_writes_outside_a_transaction_wait_for_the_next_turn() -> None:
    """Kernel outputs are committed once per turn of the event loop."""
    cell = _LoroCell()
    state = _StreamState()
    before = cell.updates

    for index in range(50):
        _output_hook([], cell.handle, state, _stream_message(f"{index}\n"))

    # Readable at once in the room's document, not sent yet.
    assert len(cell.outputs()[0]["text"].splitlines()) == 50
    assert cell.updates == before
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    assert cell.updates == before + 1


async def test_loro_writes_to_a_deleted_cell_are_dropped() -> None:
    """A cell deleted while it runs takes its outputs with it."""
    cell = _LoroCell()
    state = _StreamState()
    _output_hook([], cell.handle, state, _stream_message("1\n"))
    cell.browser.delete_cell("cell-1")

    _output_hook([], cell.handle, state, _stream_message("2\n"))
    with cell.handle.transaction():
        cell.handle.set_execution_count(1)
        cell.handle.set_execution_state("idle")
        cell.handle.delete_metadata("jupyter_server_nbmodel")

    assert cell.browser.cell_ids() == []


async def test_dedup_task_queue_empty():
    """An empty queue does not contain superseded requests."""
    queue = asyncio.Queue()

    assert await dedup_task_queue(queue) == []


async def test_dedup_task_queue_keeps_latest_cell_request():
    """Only older requests for the same string cell ID are discarded."""
    queue = asyncio.Queue()
    items = [
        ("first", "old", {"cell_id": "cell-1"}),
        ("without-cell", "unkeyed", None),
        ("latest", "new", {"cell_id": "cell-1"}),
        ("non-string-cell", "other", {"cell_id": 1}),
    ]
    for item in items:
        await queue.put(item)

    dropped = await dedup_task_queue(queue)

    assert dropped == ["first"]
    remaining = []
    while not queue.empty():
        remaining.append(queue.get_nowait())
        queue.task_done()
    assert remaining == items[1:]
    await asyncio.wait_for(queue.join(), timeout=1)


class _FakeClient:
    """A client running one cell: busy for ``busy`` seconds, then idle.

    Its execute reply follows idle unless ``reply`` is false, in which case it
    is lost and ``execute_interactive`` waits for it forever, like
    jupyter_client does.
    """

    def __init__(self, busy: float = 0, reply: bool = True):
        self.busy = busy
        self.reply = reply

    async def execute_interactive(self, code, output_hook, stdin_hook):
        await asyncio.sleep(self.busy)
        output_hook({"header": {"msg_type": "status"}, "content": {"execution_state": "idle"}})
        if not self.reply:
            await asyncio.Event().wait()
        return {"content": {"status": "ok", "execution_count": 1}}


async def test_execute_reply_timeout_starts_when_the_kernel_goes_idle():
    """A cell busy for longer than the timeout still gets its reply."""
    seen: list[dict] = []

    reply = await _execute_interactive(
        _FakeClient(busy=0.5), "slow()", seen.append, None, execute_reply_timeout=0.2
    )

    assert reply["content"]["status"] == "ok"
    # The idle status still reaches the caller's hook.
    assert seen == [{"header": {"msg_type": "status"}, "content": {"execution_state": "idle"}}]


async def test_execute_reply_timeout_gives_up_on_a_lost_reply():
    """A reply missing after idle ends the wait instead of hanging it."""
    start = time.monotonic()

    with pytest.raises(ExecuteReplyTimeoutError, match="execute_reply"):
        await _execute_interactive(
            _FakeClient(reply=False), "1", lambda msg: None, None, execute_reply_timeout=0.2
        )

    assert time.monotonic() - start < 2


async def test_execute_reply_timeout_zero_waits_forever():
    """A timeout of 0 keeps the unbounded wait."""
    execution = asyncio.ensure_future(
        _execute_interactive(
            _FakeClient(reply=False), "1", lambda msg: None, None, execute_reply_timeout=0
        )
    )

    await asyncio.sleep(0.5)

    assert not execution.done()
    execution.cancel()
    with pytest.raises(asyncio.CancelledError):
        await execution
