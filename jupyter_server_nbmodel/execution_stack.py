# Copyright (c) 2024-2025 Datalayer, Inc.
#
# Distributed under the terms of the Modified BSD License.

from __future__ import annotations

import asyncio
import inspect
import json
import threading
import typing as t
import uuid
from dataclasses import asdict

import jupyter_server
import jupyter_server.services
import jupyter_server.services.kernels
import jupyter_server.services.kernels.kernelmanager

from jupyter_server_nbmodel.actions import ExecuteReplyTimeoutError, kernel_worker
from jupyter_server_nbmodel.log import get_logger
from jupyter_server_nbmodel.models import PendingInput

if t.TYPE_CHECKING:
    from jupyter_server_nbmodel.resolver import DocumentResolver


NO_RESULT = object()

# Seconds to wait for a kernel's worker to stop when an execution is abandoned.
ABANDON_TIMEOUT = 3


async def _run_in_thread(callback: t.Callable[[], t.Any]) -> t.Any:
    """Run a blocking callback on a dedicated daemon thread."""
    result: list[t.Any] = []
    errors: list[BaseException] = []

    def run() -> None:
        try:
            result.append(callback())
        except BaseException as error:
            errors.append(error)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    while thread.is_alive():
        await asyncio.sleep(0.01)
    thread.join()
    if errors:
        raise errors[0]
    return result[0]


class ExecutionStack:
    """Execution request stack.

    It is keeping track of the execution requests.

    The request result can only be queried once.
    """

    def __init__(
        self,
        manager: jupyter_server.services.kernels.kernelmanager.AsyncMappingKernelManager,
        resolver: DocumentResolver | None,
        execute_reply_timeout: float | None = None,
        cancel_grace_period: float = 5,
    ):
        self.__manager = manager
        # Finds the executing cell in the collaboration backend's documents.
        self.__resolver = resolver
        # Seconds to wait for an execute reply once the kernel is idle.
        self.__execute_reply_timeout = execute_reply_timeout
        # Seconds a cancelled execution has to end after its interrupt.
        self.__cancel_grace_period = cancel_grace_period
        # Store execution results per kernelID per execution request ID
        self.__execution_results: dict[str, dict[str, t.Any]] = {}
        # Keep request metadata until its result is consumed so every response
        # can describe the request restored from notebook cell metadata.
        self.__execution_metadata: dict[str, dict[str, dict | None]] = {}
        # Cache kernel clients
        self.__kernel_clients: dict[str, t.Any] = {}
        # Connection information for kernels hosted by a remote Jupyter server.
        self.__remote_servers: dict[str, dict[str, str | None]] = {}
        # Store pending input per kernel ID
        self.__pending_inputs: dict[str, PendingInput] = {}
        # Store execution request parameters in order per kernel ID
        self.__tasks: dict[str, asyncio.Queue] = {}
        # Execution request queue worker per kernel ID
        self.__workers: dict[str, asyncio.Task] = {}

    def __del__(self):
        if (
            len(self.__workers)
            + len(self.__tasks)
            + len(self.__kernel_clients)
            + len(self.__pending_inputs)
        ):
            get_logger().warning(
                "Deleting active ExecutionStack. Be sure to call `await ExecutionStack.dispose()`."
            )
            self.dispose()

    def _get_local_client(self, kernel_id: str) -> t.Any:
        """Get or create a client managed by the local Jupyter server.

        ``KernelManager.client()`` hands the client a clone of the manager's
        session, session id included, and jupyter_client uses the session id
        as the ZMQ identity of the shell and stdin sockets. ipykernel sets
        ``ROUTER_HANDOVER`` on them, so any other ``km.client()`` connecting to
        the kernel takes that identity over: its replies stop reaching this
        client, the pending ``execute_reply`` with them, and the request it was
        waiting on never ends. A session id of its own keeps the identity
        distinct; the signing key is shared, so the kernel still accepts the
        messages.
        """
        if kernel_id not in self.__kernel_clients:
            km = self.__manager.get_kernel(kernel_id)
            client = km.client()
            session = getattr(client, "session", None)
            if session is not None and hasattr(session, "session"):
                session.session = str(uuid.uuid4())
            self.__kernel_clients[kernel_id] = client
        return self.__kernel_clients[kernel_id]

    async def _get_client(self, kernel_id: str) -> t.Any:
        """Get the cached kernel client for ``kernel_id``.

        Args:
            kernel_id: The kernel ID
        Returns:
            The client for the given kernel.
        """
        if kernel_id not in self.__kernel_clients:
            remote_server = self.__remote_servers.get(kernel_id)
            if remote_server is None:
                client = self._get_local_client(kernel_id)
                # A newly connected IOPub SUB socket can otherwise miss the
                # first execution messages while its subscription propagates.
                # The readiness handshake also drains startup messages before
                # the worker submits its first execution request.
                await client.wait_for_ready()
            else:
                from jupyter_kernel_client.manager import KernelHttpManager

                def create_remote_client() -> t.Any:
                    manager = KernelHttpManager(
                        server_url=remote_server["url"],
                        token=remote_server.get("token"),
                        kernel_id=kernel_id,
                    )
                    client = manager.client
                    client._server_nbmodel_remote = True
                    client.start_channels()
                    return client

                self.__kernel_clients[kernel_id] = await _run_in_thread(create_remote_client)

        return self.__kernel_clients[kernel_id]

    def _drop_client(self, kernel_id: str) -> None:
        """Close and forget the cached client of ``kernel_id``, if any."""
        client = self.__kernel_clients.pop(kernel_id, None)
        if client is not None:
            client.stop_channels()
            # Destroy the ZMQ context to release internal signaling FDs
            # (eventfd/pipe pair). stop_channels() only closes the sockets.
            # Without this, each dropped client leaks 2 FDs until GC
            # collects it.
            if getattr(client, "_created_context", False) and client.context:
                client.context.destroy(linger=0)

    async def _run_worker(self, kernel_id: str) -> None:
        """Create the kernel client and process its execution queue.

        A client whose execute reply was lost is replaced by a new one, which
        carries on with the queue.
        """
        while True:
            try:
                client = await self._get_client(kernel_id)
            except BaseException as error:
                get_logger().error("Failed to connect to kernel %s.", kernel_id, exc_info=error)
                queue = self.__tasks[kernel_id]
                while not queue.empty():
                    uid, _, _ = queue.get_nowait()
                    self.__execution_results[kernel_id][uid] = {"error": str(error)}
                    queue.task_done()
                return
            try:
                await kernel_worker(
                    kernel_id,
                    client,
                    self.__resolver,
                    self.__tasks[kernel_id],
                    self.__execution_results[kernel_id],
                    self.__pending_inputs[kernel_id],
                    execute_reply_timeout=self.__execute_reply_timeout,
                )
                return
            except ExecuteReplyTimeoutError:
                get_logger().warning(
                    "Reconnecting to kernel %s after a lost execute reply.", kernel_id
                )
                self._drop_client(kernel_id)

    async def dispose(self) -> None:
        get_logger().debug("Disposing ExecutionStack…")
        for worker in self.__workers.values():
            worker.cancel()

        for kernel_id, input_ in self.__pending_inputs.items():
            if input_.is_pending():
                await self.send_input(kernel_id, "")
        self.__pending_inputs.clear()
        # The workers were just cancelled: that is how they are expected to end.
        await asyncio.wait_for(
            asyncio.gather(*self.__workers.values(), return_exceptions=True), timeout=3
        )
        self.__workers.clear()

        await asyncio.wait_for(
            asyncio.gather(*(q.join() for q in self.__tasks.values())), timeout=3
        )
        self.__tasks.clear()

        for kernel_id in list(self.__kernel_clients):
            self._drop_client(kernel_id)
        self.__remote_servers.clear()
        self.__execution_metadata.clear()
        get_logger().debug("ExecutionStack has been disposed.")

    async def cancel(self, kernel_id: str, timeout: float | None = None) -> None:
        """Cancel execution for kernel ``kernel_id``.

        Args:
            kernel_id : Kernel identifier
            timeout: Timeout to await for completion in seconds

        Raises:
            TimeoutError: if a task is not cancelled in time
        """
        # FIXME connect this to kernel lifecycle
        get_logger().debug(f"Cancel execution for kernel {kernel_id}.")
        try:
            worker = self.__workers.pop(kernel_id, None)
            if worker is not None:
                worker.cancel()
                # Not ``wait_for``: it would re-raise the worker's own
                # CancelledError to the caller.
                await asyncio.wait({worker}, timeout=timeout)
                if not worker.done():
                    msg = f"The execution worker of kernel {kernel_id} did not stop in time."
                    raise TimeoutError(msg)
        finally:
            try:
                queue = self.__tasks.pop(kernel_id, None)
                if queue is not None:
                    await asyncio.wait_for(queue.join(), timeout=timeout)
            finally:
                self._drop_client(kernel_id)
                self.__remote_servers.pop(kernel_id, None)

    async def interrupt(self, kernel_id: str, request_id: str | None = None) -> None:
        """Interrupt the execution running in ``kernel_id``.

        Stops the cell currently running — the run a caller was waiting on —
        while leaving the kernel alive for the next request. The interrupted
        cell's execute reply comes back as an error, which the worker records
        as this request's terminal result, so a poll that was pending ends
        with an error instead of hanging, and the outputs written up to the
        interrupt stay in the document.

        This is a narrower thing than ``cancel``: ``cancel`` tears the kernel's
        worker and client down, ``interrupt`` signals the kernel and leaves it
        able to run the next cell.

        Args:
            kernel_id: Kernel identifier
            request_id: [optional] the request the caller was waiting on. When
                given it must be one this stack knows for ``kernel_id``, so
                cancelling an unknown request is refused rather than
                interrupting whatever else the kernel happens to be running.

        Raises:
            ValueError: if ``request_id`` is given and unknown for ``kernel_id``.
            NotImplementedError: for a kernel hosted by a remote Jupyter server
                whose client cannot be interrupted from here.
        """
        if request_id is not None and request_id not in self.__execution_results.get(
            kernel_id, {}
        ):
            raise ValueError(
                f"Execution request {request_id} for kernel {kernel_id} does not exists."
            )

        if self.is_remote(kernel_id):
            client = self.__kernel_clients.get(kernel_id)
            interrupt = getattr(client, "interrupt_kernel", None)
            if interrupt is None:
                raise NotImplementedError(
                    f"Cannot interrupt the remote kernel {kernel_id} from here."
                )
            get_logger().info("Interrupting remote kernel %s.", kernel_id)
            await _run_in_thread(interrupt)
            return

        get_logger().info("Interrupting kernel %s.", kernel_id)
        result = self.__manager.interrupt_kernel(kernel_id)
        if inspect.isawaitable(result):
            await result

    async def cancel_request(self, kernel_id: str, request_id: str) -> None:
        """Cancel the execution request ``request_id`` of ``kernel_id``.

        Whatever the request was doing, it has a terminal result once this
        returns, so a caller polling it is never left waiting:

        * A queued request is taken out of the queue and failed. The request
          running ahead of it is left alone.
        * A running request is interrupted. If it has not ended
          ``cancel_grace_period`` seconds later — a kernel whose reply was lost
          is idle, and an idle kernel does not answer an interrupt — it is
          abandoned: the kernel's worker and client are torn down, failing the
          requests queued behind it as any failed request does, and the next
          request starts over with a new client.

        Args:
            kernel_id: Kernel identifier
            request_id: Request identifier

        Raises:
            ValueError: if ``request_id`` is unknown for ``kernel_id``.
            NotImplementedError: for a kernel hosted by a remote Jupyter server
                whose client cannot be interrupted from here.
        """
        results = self.__execution_results.get(kernel_id, {})
        if request_id not in results:
            raise ValueError(
                f"Execution request {request_id} for kernel {kernel_id} does not exists."
            )

        if results[request_id] is NO_RESULT and self._dequeue(kernel_id, request_id):
            get_logger().info("Cancelled queued execution request %s.", request_id)
            results[request_id] = {"error": "Execution cancelled before it started."}
            return

        await self.interrupt(kernel_id, request_id)

        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.__cancel_grace_period
        while self._is_pending(kernel_id, request_id) and loop.time() < deadline:
            await asyncio.sleep(0.05)
        if not self._is_pending(kernel_id, request_id):
            return

        get_logger().warning(
            "Execution request %s did not end %gs after its interrupt; abandoning it.",
            request_id,
            self.__cancel_grace_period,
        )
        await self.cancel(kernel_id, timeout=ABANDON_TIMEOUT)
        # Unless the caller already collected the worker's own record of it.
        if request_id in results:
            results[request_id] = {
                "error": (
                    "Execution cancelled; the kernel did not end it within "
                    f"{self.__cancel_grace_period:g}s of the interrupt."
                )
            }

    def _dequeue(self, kernel_id: str, request_id: str) -> bool:
        """Take ``request_id`` out of the queue of ``kernel_id``.

        Synchronous on purpose: with no ``await`` between draining the queue
        and refilling it, the worker cannot take a request in between.

        Returns:
            Whether the request was queued.
        """
        queue = self.__tasks.get(kernel_id)
        if queue is None:
            return False
        items = []
        while not queue.empty():
            items.append(queue.get_nowait())
            # Balance the original put; the kept items are put back below.
            queue.task_done()
        for item in items:
            if item[0] != request_id:
                queue.put_nowait(item)
        return queue.qsize() < len(items)

    def _is_pending(self, kernel_id: str, request_id: str) -> bool:
        """Whether ``request_id`` is still queued or running."""
        result = self.__execution_results.get(kernel_id, {}).get(request_id)
        return result is NO_RESULT or (isinstance(result, dict) and result.get("pending") is True)

    async def send_input(self, kernel_id: str, value: str) -> None:
        """Send input ``value`` to the kernel ``kernel_id``.

        Args:
            kernel_id : Kernel identifier
            value: Input value
        """
        try:
            client = await self._get_client(kernel_id)
        except KeyError as e:
            raise ValueError(f"Unable to find kernel {kernel_id}") from e

        # only send stdin reply if there *was not* another request
        # or execution finished while we were reading.
        stdin_ready = client.stdin_channel.msg_ready()
        shell_ready = client.shell_channel.msg_ready()
        if inspect.isawaitable(stdin_ready):
            stdin_ready = await stdin_ready
        if inspect.isawaitable(shell_ready):
            shell_ready = await shell_ready
        if not (stdin_ready or shell_ready):
            client.input(value)
        # Cleared whichever branch was taken. The request is answered in one
        # and overtaken in the other — the kernel asked again, or finished —
        # so in neither is it still pending. Clearing only after sending left
        # the stack advertising an input nobody would ever answer again: the
        # caller had been told CREATED, and every later poll kept returning
        # the same prompt.
        self.__pending_inputs[kernel_id].clear()

    def is_remote(self, kernel_id: str) -> bool:
        """Whether ``kernel_id`` is connected through a remote Jupyter server."""
        return kernel_id in self.__remote_servers

    def get(self, kernel_id: str, uid: str) -> t.Any:
        """Get the request ``uid`` results, its pending input or None.

        Args:
            kernel_id : Kernel identifier
            uid : Request identifier

        Returns:
            Any: None if the request is pending else its result or the kernel pending input.

        Raises:
            ValueError: If the request ``uid`` does not exists.
        """
        kernel_results = self.__execution_results.get(kernel_id, {})
        if uid not in kernel_results:
            raise ValueError(f"Execution request {uid} for kernel {kernel_id} does not exists.")

        metadata = self.__execution_metadata.get(kernel_id, {}).get(uid)
        request_context = {
            "request_id": uid,
            "kernel_id": kernel_id,
            "request_url": f"/api/kernels/{kernel_id}/requests/{uid}",
            "cell_id": metadata.get("cell_id") if isinstance(metadata, dict) else None,
            "document_path": (
                metadata.get("document_path") if isinstance(metadata, dict) else None
            ),
        }

        if self.__pending_inputs[kernel_id].is_pending():
            get_logger().info(f"Kernel '{kernel_id}' has a pending input.")
            # Check the request id is the one matching the appearance of the input
            # Otherwise another cell still looking for its results may capture the
            # pending input
            input_ = self.__pending_inputs[kernel_id]
            if uid == input_.request_id:
                return {
                    **asdict(input_.content),
                    **request_context,
                    "pending": True,
                    "request_status": "input",
                }

        result = kernel_results[uid]
        if result == NO_RESULT:
            return {
                **request_context,
                "pending": True,
                "request_status": "queued",
                "outputs": "[]",
            }
        elif isinstance(result, dict) and result.get("pending") is True:
            # Return a serialized snapshot while retaining the mutable progress
            # object until the worker replaces it with the final result.
            return {
                **request_context,
                "pending": True,
                "request_status": "running",
                "outputs": json.dumps(result.get("outputs", [])),
            }
        else:
            self.__execution_metadata.get(kernel_id, {}).pop(uid, None)
            return {
                **kernel_results.pop(uid),
                **request_context,
                "pending": False,
                "request_status": "complete",
            }

    def pending(self, kernel_id: str) -> list[dict[str, t.Any]]:
        """Describe active requests without consuming their final results."""
        requests: list[dict[str, t.Any]] = []
        for uid, result in self.__execution_results.get(kernel_id, {}).items():
            metadata = self.__execution_metadata.get(kernel_id, {}).get(uid)
            context = {
                "request_id": uid,
                "kernel_id": kernel_id,
                "request_url": f"/api/kernels/{kernel_id}/requests/{uid}",
                "cell_id": metadata.get("cell_id") if isinstance(metadata, dict) else None,
                "document_path": (
                    metadata.get("document_path") if isinstance(metadata, dict) else None
                ),
                "pending": True,
            }
            if result == NO_RESULT:
                requests.append({**context, "request_status": "queued", "outputs": "[]"})
            elif isinstance(result, dict) and result.get("pending") is True:
                requests.append(
                    {
                        **context,
                        "request_status": "running",
                        "outputs": json.dumps(result.get("outputs", [])),
                    }
                )
        return requests

    def put(
        self,
        kernel_id: str,
        snippet: str,
        metadata: dict | None = None,
        remote_server: dict[str, str | None] | None = None,
    ) -> str:
        """Add a asynchronous execution request.

        Args:
            kernel_id: Kernel ID
            snippet: Snippet to be executed
            metadata: [optional] Snippet metadata
            remote_server: [optional] Remote Jupyter server connection

        Returns:
            Request identifier
        """
        uid = str(uuid.uuid4())

        if remote_server is not None:
            self.__remote_servers[kernel_id] = remote_server

        if kernel_id not in self.__execution_results:
            self.__execution_results[kernel_id] = {}
        if kernel_id not in self.__execution_metadata:
            self.__execution_metadata[kernel_id] = {}
        # Make the stack aware a request `uid` exists.
        self.__execution_results[kernel_id][uid] = NO_RESULT
        self.__execution_metadata[kernel_id][uid] = metadata
        if kernel_id not in self.__pending_inputs:
            self.__pending_inputs[kernel_id] = PendingInput()
        if kernel_id not in self.__tasks:
            self.__tasks[kernel_id] = asyncio.Queue()

        self.__tasks[kernel_id].put_nowait((uid, snippet, metadata))

        # A worker that has stopped — it could not connect, or the kernel
        # failed under it — would otherwise leave this request queued forever.
        worker = self.__workers.get(kernel_id)
        if worker is None or worker.done():
            self.__workers[kernel_id] = asyncio.create_task(self._run_worker(kernel_id))
        return uid
