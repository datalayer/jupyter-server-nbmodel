# Copyright (c) 2024-2025 Datalayer, Inc.
#
# Distributed under the terms of the Modified BSD License.

"""Where Loro notebook rooms are kept: the notebook file, through Jupyter's
ContentsManager, and a Loro snapshot beside it in a store directory.

The ``.ipynb`` is the canonical format: it is what Jupyter and every other
tool read, so the room is saved back to it. The snapshot keeps the Loro
history, so a client that reconnects after the room left memory merges what
it holds instead of duplicating it, and a cold load does not parse the
notebook again.

A file changed on disk by something else than the room (git, an editor, a
script) is merged into the room cell by cell: the room is never replaced.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import typing as t
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from jupyter_core.utils import ensure_async
from loro import LoroDoc
from loro_sync._loro import LoroError, loro_call
from loro_sync.kinds.notebook import NotebookModel, new_cell_id
from tornado.web import HTTPError

from jupyter_server_nbmodel.log import get_logger

#: Origin of the commit that brings a change of the file into the room.
FILE_ORIGIN = "jupyter-server-nbmodel:file"

# Set by Jupyter on read, from the notebook's signature; never written to the file.
_TRANSIENT_CELL_METADATA = ("trusted",)


def _plain(value: t.Any) -> t.Any:
    """A JSON-like copy made of plain dicts and lists (nbformat hands out
    `NotebookNode`s)."""
    if isinstance(value, Mapping):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def _join(value: t.Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return "".join(value)


def normalize_notebook(
    notebook: Mapping[str, t.Any], known_ids: t.Sequence[str] = ()
) -> dict[str, t.Any]:
    """An nbformat notebook as the room holds it: plain values, every cell
    with an id, sources and stream texts as one string.

    A cell without an id (nbformat < 4.5) takes the id the cell at its
    position has in `known_ids`, else a new one; the notebook is then 4.5.
    """
    data = _plain(notebook)
    cells = data.get("cells")
    if not isinstance(cells, list):
        msg = "Not an nbformat notebook"
        raise ValueError(msg)
    seen: set[str] = set()
    for index, cell in enumerate(cells):
        cell_id = cell.get("id")
        if not cell_id or cell_id in seen:
            known = known_ids[index] if index < len(known_ids) else None
            cell_id = known if known and known not in seen else new_cell_id()
            cell["id"] = cell_id
        seen.add(cell_id)
        cell["source"] = _join(cell.get("source"))
        cell.setdefault("metadata", {})
        if cell.get("cell_type") == "code":
            cell.setdefault("execution_count", None)
            for output in cell.setdefault("outputs", []):
                if output.get("output_type") == "stream":
                    output["text"] = _join(output.get("text"))
    data.setdefault("metadata", {})
    data.setdefault("nbformat", 4)
    if data["nbformat"] == 4 and data.get("nbformat_minor", 0) < 5:
        data["nbformat_minor"] = 5
    return data


def _comparable(cell: Mapping[str, t.Any]) -> dict[str, t.Any]:
    """A cell without what does not make it to the file."""
    metadata = cell.get("metadata") or {}
    if any(key in metadata for key in _TRANSIENT_CELL_METADATA):
        cell = dict(cell)
        cell["metadata"] = {
            key: value for key, value in metadata.items() if key not in _TRANSIENT_CELL_METADATA
        }
    return t.cast(dict, cell)


def same_content(left: Mapping[str, t.Any], right: Mapping[str, t.Any]) -> bool:
    """Whether two normalized notebooks would be the same file."""
    left_cells, right_cells = left.get("cells") or [], right.get("cells") or []
    return (
        len(left_cells) == len(right_cells)
        and (left.get("metadata") or {}) == (right.get("metadata") or {})
        and all(_comparable(a) == _comparable(b) for a, b in zip(left_cells, right_cells))
    )


def _merge_cell(
    model: NotebookModel, cell_id: str, base: Mapping[str, t.Any], incoming: Mapping[str, t.Any]
) -> None:
    """Apply to a cell of the room what changed between `base` and `incoming`."""
    if base.get("cell_type") != incoming.get("cell_type") or base.get(
        "attachments"
    ) != incoming.get("attachments"):
        model[model.index_of(cell_id)] = dict(incoming)
        return
    if base.get("source") != incoming.get("source"):
        # A text diff: what was typed elsewhere in the cell meanwhile stays.
        model.set_cell_source(cell_id, incoming.get("source") or "")
    old_metadata, new_metadata = base.get("metadata") or {}, incoming.get("metadata") or {}
    for key, value in new_metadata.items():
        if key not in _TRANSIENT_CELL_METADATA and old_metadata.get(key, _MISSING) != value:
            model.set_cell_metadata(cell_id, key, value)
    for key in old_metadata:
        if key not in new_metadata and key not in _TRANSIENT_CELL_METADATA:
            model.delete_cell_metadata(cell_id, key)
    if incoming.get("cell_type") == "code":
        if base.get("execution_count") != incoming.get("execution_count"):
            model.set_execution_count(cell_id, incoming.get("execution_count"))
        if (base.get("outputs") or []) != (incoming.get("outputs") or []):
            model.set_outputs(cell_id, incoming.get("outputs") or [])


_MISSING = object()


def merge_notebook(
    model: NotebookModel, base: Mapping[str, t.Any] | None, incoming: Mapping[str, t.Any]
) -> bool:
    """Bring into the room what the file changed, by cell id.

    `base` is the notebook as the room and the file last agreed on it (what
    was last read from or written to the file); `incoming` is the file now.
    Only what differs between the two is applied to the room: a cell added to
    the file is inserted, one removed from it is deleted, one whose content
    changed is updated in place (its source as a text diff). What the room
    changed meanwhile and the file did not stays.

    Both are normalized notebooks. The caller commits. Returns whether the
    room was touched.
    """
    base_cells = {cell["id"]: cell for cell in (base or {}).get("cells") or []}
    base_order = list(base_cells)
    incoming_cells = {cell["id"]: cell for cell in incoming.get("cells") or []}
    incoming_order = list(incoming_cells)
    in_room = set(model.cell_ids())
    touched = False

    for cell_id in base_order:
        if cell_id not in incoming_cells and cell_id in in_room:
            model.delete_cell(cell_id)
            in_room.discard(cell_id)
            touched = True

    for cell_id in incoming_order:
        before = base_cells.get(cell_id)
        if before is None or cell_id not in in_room:
            continue
        after = incoming_cells[cell_id]
        if _comparable(before) != _comparable(after):
            _merge_cell(model, cell_id, before, after)
            touched = True

    previous: str | None = None
    for cell_id in incoming_order:
        if cell_id not in base_cells and cell_id not in in_room:
            # After the nearest cell before it in the file that the room has.
            position = 0 if previous is None else model.index_of(previous) + 1
            model.insert(position, dict(incoming_cells[cell_id]))
            in_room.add(cell_id)
            touched = True
        if cell_id in in_room:
            previous = cell_id

    kept_before = [cell_id for cell_id in base_order if cell_id in incoming_cells]
    kept_after = [cell_id for cell_id in incoming_order if cell_id in base_cells]
    if kept_before != kept_after:
        # The file reordered its cells: the room follows the file's order.
        for position, cell_id in enumerate(c for c in incoming_order if c in in_room):
            if model.index_of(cell_id) != position:
                model.move_cell(cell_id, position)
                touched = True

    old_metadata = (base or {}).get("metadata") or {}
    new_metadata = incoming.get("metadata") or {}
    for key, value in new_metadata.items():
        if old_metadata.get(key, _MISSING) != value:
            model.set_metadata(key, value)
            touched = True
    for key in old_metadata:
        if key not in new_metadata:
            model.delete_metadata(key)
            touched = True
    return touched


@dataclass
class FileState:
    """What the store knows of a room's file."""

    #: The notebook's path, as the ContentsManager names it.
    path: str
    #: The file's modification time when it was last read or written here.
    last_modified: str | None = None
    #: The notebook as the room and the file last agreed on it.
    base: dict[str, t.Any] | None = None


class ContentsRoomStore:
    """A `loro_sync.rooms.RoomStore` over Jupyter's ContentsManager.

    Args:
        contents_manager: Jupyter Server's contents manager.
        resolve_path: the path of the notebook a room id names, None when it
            names none.
        snapshot_dir: the directory of the Loro snapshots.
    """

    def __init__(
        self,
        contents_manager: t.Any,
        resolve_path: t.Callable[[str], str | None],
        snapshot_dir: str | os.PathLike,
    ):
        self.contents_manager = contents_manager
        self.resolve_path = resolve_path
        self.snapshot_dir = Path(snapshot_dir)
        self.states: dict[str, FileState] = {}
        #: Applies a change of the file to the live room and returns the room
        #: as an nbformat dict; None when the room is not in memory. Set by
        #: the room service.
        self.merge_live: t.Callable[[str, dict | None, dict], dict | None] | None = None
        #: How many times a change made to a file outside its room was merged.
        self.external_merges = 0

    # -- files of the store directory

    def _file(self, room_id: str, suffix: str) -> Path:
        name = hashlib.sha256(room_id.encode("utf-8")).hexdigest()[:40]
        return self.snapshot_dir / f"{name}{suffix}"

    @staticmethod
    def _read(path: Path) -> bytes | None:
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            return None
        return data or None

    @staticmethod
    def _write(path: Path, data: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        temporary.write_bytes(data)
        os.replace(temporary, path)

    async def _write_stamp(self, room_id: str, state: FileState) -> None:
        stamp = {"room_id": room_id, "path": state.path, "last_modified": state.last_modified}
        await asyncio.to_thread(
            self._write, self._file(room_id, ".json"), json.dumps(stamp).encode("utf-8")
        )

    async def _read_stamp(self, room_id: str) -> dict[str, t.Any]:
        raw = await asyncio.to_thread(self._read, self._file(room_id, ".json"))
        if raw is None:
            return {}
        try:
            stamp = json.loads(raw)
        except ValueError:
            return {}
        return stamp if isinstance(stamp, dict) else {}

    # -- the notebook file

    def path_of(self, room_id: str) -> str:
        path = self.resolve_path(room_id)
        if not path:
            msg = f"Room {room_id!r} names no notebook"
            raise ValueError(msg)
        return path

    async def last_modified(self, path: str) -> str | None:
        """The file's modification time; None when there is no such file."""
        try:
            model = await ensure_async(self.contents_manager.get(path, content=False))
        except HTTPError as error:
            if error.status_code == 404:
                return None
            raise
        return _stamp(model.get("last_modified"))

    async def read_file(
        self, path: str, known_ids: t.Sequence[str] = ()
    ) -> tuple[dict[str, t.Any], str | None] | None:
        """The notebook, normalized, and its modification time; None when
        there is no such file."""
        try:
            model = await ensure_async(
                self.contents_manager.get(path, content=True, type="notebook", format="json")
            )
        except HTTPError as error:
            if error.status_code == 404:
                return None
            raise
        return normalize_notebook(model["content"], known_ids), _stamp(model.get("last_modified"))

    async def external_change(self, room_id: str) -> dict[str, t.Any] | None:
        """The file's content when something else than the room changed it
        since it was last read or written here, else None.

        Costs one stat when nothing changed. The change is taken note of: it
        is reported once.
        """
        state = self.states.get(room_id)
        if state is None:
            return None
        path = self.path_of(room_id)
        modified = await self.last_modified(path)
        if modified is None or (modified == state.last_modified and path == state.path):
            return None
        known = [cell["id"] for cell in (state.base or {}).get("cells") or []]
        read = await self.read_file(path, known)
        if read is None:
            return None
        incoming, state.last_modified = read
        state.path = path
        if state.base is not None and same_content(state.base, incoming):
            # Rewritten or touched, with the same content.
            return None
        return incoming

    # -- RoomStore

    async def load_snapshot(self, kind: str, room_id: str) -> bytes | None:
        """The stored snapshot, unless the file is what must be read.

        The snapshot is the room when the file is as the room last left it.
        When the file was changed since, the change is merged into the
        snapshot's history; without a snapshot, or with one that does not
        load, the room is built from the file (`load_canonical`).
        """
        path = self.path_of(room_id)
        snapshot = await asyncio.to_thread(self._read, self._file(room_id, ".loro"))
        if snapshot is None:
            return None
        modified = await self.last_modified(path)
        if modified is None:
            msg = f"Notebook {path!r} does not exist"
            raise ValueError(msg)
        stamp = await self._read_stamp(room_id)
        if stamp.get("last_modified") == modified and stamp.get("path") == path:
            self.states[room_id] = FileState(path, modified)
            return snapshot
        # The file changed while the room was not in memory.
        doc = LoroDoc()
        try:
            loro_call(doc.import_, snapshot)
            model = NotebookModel(doc, origin=FILE_ORIGIN)
            base = normalize_notebook(model.as_dict())
        except (LoroError, ValueError) as error:
            get_logger().warning(
                "Snapshot of room %s does not load (%s): reading %r", room_id, error, path
            )
            return None
        read = await self.read_file(path, [cell["id"] for cell in base["cells"]])
        if read is None:
            msg = f"Notebook {path!r} does not exist"
            raise ValueError(msg)
        incoming, modified = read
        self.states[room_id] = FileState(path, modified, incoming)
        if same_content(base, incoming):
            await self._write_stamp(room_id, self.states[room_id])
            return snapshot
        with model.batch():
            merge_notebook(model, base, incoming)
        self.external_merges += 1
        get_logger().info("Merged the changes made to %r while its room was closed", path)
        from loro import ExportMode

        return doc.export(ExportMode.Snapshot())

    async def save_snapshot(self, kind: str, room_id: str, snapshot: bytes) -> None:
        await asyncio.to_thread(self._write, self._file(room_id, ".loro"), snapshot)

    async def load_canonical(self, kind: str, room_id: str) -> dict[str, t.Any]:
        path = self.path_of(room_id)
        read = await self.read_file(path)
        if read is None:
            msg = f"Notebook {path!r} does not exist"
            raise ValueError(msg)
        content, modified = read
        self.states[room_id] = FileState(path, modified, content)
        return content

    async def save_canonical(self, kind: str, room_id: str, data: dict[str, t.Any]) -> None:
        """Write the room to its notebook file.

        A file that something else changed meanwhile is first merged into the
        room, and what is written is the merge: neither side is overwritten.
        """
        path = self.path_of(room_id)
        state = self.states.setdefault(room_id, FileState(path))
        incoming = await self.external_change(room_id)
        if incoming is not None and self.merge_live is not None:
            merged = self.merge_live(room_id, state.base, incoming)
            if merged is not None:
                data = merged
        model = await ensure_async(
            self.contents_manager.save({"type": "notebook", "format": "json", "content": data}, path)
        )
        state.path = path
        state.last_modified = _stamp(model.get("last_modified"))
        state.base = data
        await self._write_stamp(room_id, state)

    def forget(self, room_id: str) -> None:
        """Drop what is remembered of a room that left memory."""
        self.states.pop(room_id, None)


def _stamp(value: t.Any) -> str | None:
    if value is None:
        return None
    return value.isoformat() if hasattr(value, "isoformat") else str(value)
