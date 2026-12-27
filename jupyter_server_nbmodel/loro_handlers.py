# Copyright (c) 2024-2025 Datalayer, Inc.
#
# Distributed under the terms of the Modified BSD License.

"""The HTTP and WebSocket routes of the Loro notebook rooms."""

from __future__ import annotations

import asyncio
import json
import typing as t
from http import HTTPStatus

import tornado
from jupyter_core.utils import ensure_async
from jupyter_server.auth import authorized
from jupyter_server.auth.decorator import ws_authenticated
from jupyter_server.base.handlers import APIHandler, JupyterHandler
from jupyter_server.base.websocket import WebSocketMixin
from loro_sync.protocol import KIND_NOTEBOOK
from loro_sync.rooms import tornado_handler

from jupyter_server_nbmodel.log import get_logger

if t.TYPE_CHECKING:
    from jupyter_server_nbmodel.loro_service import LoroRoomService

# A snapshot is one frame, and a notebook's outputs can be large.
MAX_MESSAGE_SIZE = 256 * 1024 * 1024


def room_websocket_handler(service: LoroRoomService) -> type:
    """The WebSocket handler class of the service's rooms.

    It is routed with the kind and the room id as its two groups. The
    connection is authenticated like any Jupyter WebSocket (token or cookie);
    what it may do in the room is decided by the service from Jupyter's
    authorizer.
    """

    class LoroRoomWebSocketHandler(WebSocketMixin, tornado_handler(service.server), JupyterHandler):
        auth_resource = "contents"

        @property
        def max_message_size(self) -> int:
            return MAX_MESSAGE_SIZE

        @ws_authenticated
        async def get(self, *args: t.Any, **kwargs: t.Any) -> None:
            return await super().get(*args, **kwargs)

        def open(self, *args: t.Any, **kwargs: t.Any) -> t.Any:
            # Frames are small and frequent (keystrokes, output chunks): left
            # to Nagle's algorithm they wait for the peer's delayed ACK, tens
            # of milliseconds each.
            self.set_nodelay(True)
            return super().open(*args, **kwargs)

    return LoroRoomWebSocketHandler


class LoroSessionHandler(APIHandler):
    """Resolves a notebook path to the room to join."""

    auth_resource = "contents"

    def initialize(self, service: LoroRoomService, *args: t.Any, **kwargs: t.Any) -> None:
        super().initialize(*args, **kwargs)
        self._service = service

    @tornado.web.authenticated
    @authorized
    async def put(self, path: str) -> None:
        """Answer ``{"roomId", "fileId"?, "format", "type"}`` for the notebook
        at `path`.

        The room is joined at ``/api/loro/ws/notebook/<roomId>``, and `roomId`
        is the `document_id` of an execution request.
        """
        path = path.strip("/")
        body = self.get_json_body() or {}
        if body.get("type", KIND_NOTEBOOK) != KIND_NOTEBOOK or body.get("format", "json") != "json":
            raise tornado.web.HTTPError(
                HTTPStatus.BAD_REQUEST, reason="Only notebooks (type notebook, format json)."
            )
        # 404 when there is no such file, as the contents API answers.
        model = await ensure_async(self.contents_manager.get(path, content=False))
        if model.get("type") != KIND_NOTEBOOK:
            raise tornado.web.HTTPError(
                HTTPStatus.BAD_REQUEST, reason=f"{path!r} is not a notebook."
            )
        try:
            room_id, file_id = self._service.room_id_for(path)
        except FileNotFoundError as error:
            raise tornado.web.HTTPError(HTTPStatus.NOT_FOUND, reason=str(error)) from error
        # Loaded while the client opens its WebSocket.
        preload = asyncio.ensure_future(self._service.server.open_room(KIND_NOTEBOOK, room_id))
        preload.add_done_callback(_log_failed_preload)
        answer = {"roomId": room_id, "format": "json", "type": KIND_NOTEBOOK}
        if file_id is not None:
            answer["fileId"] = file_id
        self.finish(json.dumps(answer))


def _log_failed_preload(task: asyncio.Future) -> None:
    if not task.cancelled() and task.exception() is not None:
        get_logger().warning("Loading a room ahead of its first connection failed: %s", task.exception())
