"""Backend entry point: ``python -m chessvision.server``.

Binds 127.0.0.1 on a free port (or CHESSVISION_PORT) and prints one line
``CHESSVISION_READY {"port": ...}`` to stdout when ready, which the Electron
main process waits for. If stdin is a pipe and is closed (the UI died), the
backend shuts itself down so no orphaned engine processes remain.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import signal
import socket
import sys
import threading

import uvicorn

from .api.app import create_app
from .api.state import AppState
from .config import AppConfig
from .logging_setup import configure_logging

log = logging.getLogger("chessvision.server")


def _bind(port: int) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if sys.platform != "win32":
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", port))
    sock.listen(64)
    sock.setblocking(False)
    return sock


def _watch_stdin(loop: asyncio.AbstractEventLoop, event: asyncio.Event) -> None:
    def run() -> None:
        try:
            while sys.stdin.buffer.read(1):
                pass
        except Exception:  # noqa: BLE001
            pass
        log.info("stdin closed; shutting down")
        loop.call_soon_threadsafe(event.set)

    threading.Thread(target=run, name="stdin-watch", daemon=True).start()


async def serve(config: AppConfig) -> None:
    state = AppState.build(config)
    shutdown = asyncio.Event()
    state.shutdown_event = shutdown
    app = create_app(state)
    sock = _bind(config.port)
    port = sock.getsockname()[1]
    uv_config = uvicorn.Config(app, log_level=config.log_level.lower(), access_log=False, lifespan="on", ws_max_size=1 << 20)
    server = uvicorn.Server(uv_config)
    server.install_signal_handlers = lambda: None  # we handle shutdown ourselves

    loop = asyncio.get_running_loop()
    if os.environ.get("CHESSVISION_WATCH_STDIN") == "1":
        _watch_stdin(loop, shutdown)
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, shutdown.set)
        except (NotImplementedError, RuntimeError):  # Windows
            signal.signal(sig, lambda *_: loop.call_soon_threadsafe(shutdown.set))

    serve_task = asyncio.create_task(server.serve(sockets=[sock]))
    while not server.started:
        if serve_task.done():
            serve_task.result()
            return
        await asyncio.sleep(0.05)
    print("CHESSVISION_READY " + json.dumps({"port": port, "pid": os.getpid()}), flush=True)
    log.info("Backend listening on http://127.0.0.1:%d", port)

    stop_wait = asyncio.create_task(shutdown.wait())
    await asyncio.wait({serve_task, stop_wait}, return_when=asyncio.FIRST_COMPLETED)
    server.should_exit = True
    try:
        await asyncio.wait_for(serve_task, timeout=15)
    except asyncio.TimeoutError:
        log.warning("Forced exit after shutdown timeout")


def main() -> None:
    config = AppConfig.from_env()
    config.ensure_dirs()
    configure_logging(config.log_dir, config.log_level)
    try:
        asyncio.run(serve(config))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
