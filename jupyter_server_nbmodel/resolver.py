# Copyright (c) 2024-2025 Datalayer, Inc.
#
# Distributed under the terms of the Modified BSD License.

"""How an execution finds the cell it writes into.

The execution code knows nothing of the collaboration backend: it asks a
`DocumentResolver` for the cell being executed and writes through the
`CellHandle` it gets back. There is one resolver per backend: `YjsDocumentResolver`
here (over ``jupyter_server_ydoc``) and ``LoroDocumentResolver`` in
`jupyter_server_nbmodel.loro_service`.
"""

from __future__ import annotations

import typing as t
from contextlib import contextmanager

from jupyter_server_nbmodel.log import get_logger

if t.TYPE_CHECKING:
    try:
        import jupyter_server_ydoc
        import pycrdt as y
    except ImportError:
        # optional dependencies
        ...

BACKEND_LORO = "loro"
BACKEND_YJS = "yjs"
BACKENDS = (BACKEND_LORO, BACKEND_YJS)


class CellHandle(t.Protocol):
    """The code cell an execution writes into.

    Every method is synchronous and runs on the server's event loop.
    """

    cell_id: str
    #: The id of the document (the room) the cell is in.
    document_id: str

    def transaction(self) -> t.ContextManager[None]:
        """Group writes into one change of the shared document, sent when the
        block ends."""

    def clear_outputs(self) -> None: ...

    def last_output(self) -> dict[str, t.Any] | None:
        """The cell's last output as an nbformat dict (a stream's text as one
        string), None when it has none."""

    def append_output(self, output: dict[str, t.Any]) -> None:
        """Append an nbformat output."""

    def append_stream_text(self, text: str, position: int | None = None) -> None:
        """Write text into the last output, a stream.

        Without a `position` the text is appended. With one, a character
        index (not a UTF-8 byte offset), what the stream holds from there on
        is replaced by the text.
        """

    def set_execution_count(self, count: int | None) -> None: ...

    def set_execution_state(self, state: str) -> None:
        """`running` or `idle`."""

    def set_metadata(self, key: str, value: t.Any) -> None: ...

    def delete_metadata(self, key: str) -> None:
        """Remove a metadata key; nothing happens when it is not there."""

    def release(self) -> None:
        """The execution is over: nothing more is written through this handle."""


class DocumentResolver(t.Protocol):
    """Finds the cell of a shared notebook an execution writes into."""

    #: `loro` or `yjs`.
    backend: str

    async def get_cell(
        self,
        cell_id: str,
        *,
        document_id: str | None = None,
        path: str | None = None,
    ) -> CellHandle | None:
        """The code cell `cell_id` of the document named by its id (the room
        id) or its path; None when the document or the cell is not found.

        Both names may be given: the first document that holds the cell wins.

        Raises:
            KeyError: the cell is not a code cell.
        """


class YCellHandle:
    """A code cell of a ``jupyter_ydoc`` notebook."""

    def __init__(self, ycell: t.Any, cell_id: str = "", document_id: str = ""):
        self._ycell = ycell
        self.cell_id = cell_id
        self.document_id = document_id

    @property
    def _doc(self) -> t.Any:
        doc = getattr(self._ycell, "doc", None)
        return doc if doc is not None else self._ycell["outputs"].doc

    def transaction(self) -> t.ContextManager[None]:
        return self._transaction()

    @contextmanager
    def _transaction(self) -> t.Iterator[None]:
        with self._doc.transaction():
            yield

    def clear_outputs(self) -> None:
        del self._ycell["outputs"][:]

    def last_output(self) -> dict[str, t.Any] | None:
        outputs = self._ycell["outputs"]
        if not len(outputs):
            return None
        last = outputs[-1]
        return last.to_py() if hasattr(last, "to_py") else last

    def append_output(self, output: dict[str, t.Any]) -> None:
        outputs = self._ycell["outputs"]
        if output.get("output_type") == "stream":
            from pycrdt import Map, Text

            with outputs.doc.transaction():
                youtput = dict(output)
                youtput["text"] = Text(_joined(output.get("text")))
                outputs.append(Map(youtput))
        else:
            with outputs.doc.transaction():
                outputs.append(output)

    def append_stream_text(self, text: str, position: int | None = None) -> None:
        from pycrdt import Text

        outputs = self._ycell["outputs"]
        last_output = outputs[-1]
        previous_text = last_output["text"]
        if isinstance(previous_text, Text):
            # Only what changed: a stream that grows is appended to, and one
            # that a carriage return rewrote has its tail replaced. Never the
            # whole value — restructuring a nested Yjs value is what once left
            # a notebook empty.
            with outputs.doc.transaction():
                if position is not None:
                    # pycrdt indexes Text by UTF-8 byte offset.
                    del previous_text[len(str(previous_text)[:position].encode("utf-8")) :]
                previous_text += text
        else:
            actual = _joined(previous_text)
            kept = actual if position is None else actual[:position]
            with outputs.doc.transaction():
                last_output["text"] = Text(kept + text)

    def set_execution_count(self, count: int | None) -> None:
        self._ycell["execution_count"] = count

    def set_execution_state(self, state: str) -> None:
        self._ycell["execution_state"] = state

    def set_metadata(self, key: str, value: t.Any) -> None:
        self._ycell["metadata"][key] = value

    def delete_metadata(self, key: str) -> None:
        metadata = self._ycell["metadata"]
        if key in metadata:
            del metadata[key]

    def release(self) -> None:
        pass


def _joined(value: t.Any) -> str:
    """nbformat text: a string, or a list of strings to join."""
    if isinstance(value, list):
        return "".join(value)
    return str(value) if value else ""


class YjsDocumentResolver:
    """Resolves cells in the rooms of the ``jupyter_server_ydoc`` extension."""

    backend = BACKEND_YJS

    def __init__(self, ydoc_extension: jupyter_server_ydoc.app.YDocExtension):
        self._ydoc = ydoc_extension

    async def get_cell(
        self,
        cell_id: str,
        *,
        document_id: str | None = None,
        path: str | None = None,
    ) -> CellHandle | None:
        # Neither identifier is fully reliable on its own: the document_id names a
        # collaboration room that may predate a server restart, while the
        # document_path comes from the kernel session, whose path can be a
        # placeholder or name a different file than the executing document (several
        # Datalayer editors share one kernel session). Resolve candidates from both
        # and keep the first document that actually contains the executing cell.
        ycell: y.Map | None = None
        candidates: list[t.Any] = []
        if document_id is not None:
            candidate = await self._ydoc.get_document(room_id=document_id, copy=False)
            if candidate is not None:
                candidates.append(candidate)
        if isinstance(path, str) and path:
            candidate = await self._ydoc.get_document(
                path=path,
                content_type="notebook",
                file_format="json",
                copy=False,
            )
            if candidate is not None:
                candidates.append(candidate)
        if not candidates:
            msg = f"Document at path {path!r} with ID {document_id!r} not found."
            get_logger().warning(msg)
            return None
        for candidate in candidates:
            ycells = filter(lambda c: c["id"] == cell_id, candidate.ycells)
            ycell = next(ycells, None)
            if ycell is not None:
                # Check if there is more than one cell
                if next(ycells, None) is not None:
                    get_logger().warning("Multiple cells have the same ID '%s'.", cell_id)
                break
        if ycell is None:
            msg = (
                f"Cell with ID {cell_id} not found in document at path {path!r} "
                f"with ID {document_id!r}."
            )
            get_logger().warning(msg)
            return None
        if ycell["cell_type"] != "code":
            msg = f"Cell with ID {cell_id} of document {document_id} is not of type code."
            get_logger().error(msg)
            raise KeyError(
                msg,
            )
        return YCellHandle(ycell, cell_id, document_id or "")
