"""FastAPI web chat backend with WebSocket support."""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any, Callable, Coroutine

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

logger = logging.getLogger(__name__)

_WEB_DIR = Path(__file__).resolve().parent.parent.parent / "web"


class WebUI:
    """FastAPI-based web chat interface with WebSocket streaming."""

    def __init__(self, host: str = "127.0.0.1", port: int = 8420):
        self.host = host
        self.port = port
        self._app = FastAPI(title="Computer Control Agent")
        self._connections: list[WebSocket] = []
        self._message_handler: Callable[[str], Coroutine] | None = None
        self._setup_routes()

    @property
    def app(self) -> FastAPI:
        return self._app

    def set_message_handler(self, handler: Callable[[str], Coroutine]) -> None:
        """Register a callback for incoming user messages."""
        self._message_handler = handler

    def _setup_routes(self) -> None:
        @self._app.get("/")
        async def serve_index():
            index_path = _WEB_DIR / "index.html"
            if index_path.exists():
                return FileResponse(index_path)
            return HTMLResponse("<h1>Computer Control Agent</h1><p>web/ directory not found</p>")

        @self._app.get("/style.css")
        async def serve_css():
            return FileResponse(_WEB_DIR / "style.css", media_type="text/css")

        @self._app.get("/app.js")
        async def serve_js():
            return FileResponse(_WEB_DIR / "app.js", media_type="application/javascript")

        @self._app.websocket("/ws")
        async def websocket_endpoint(ws: WebSocket):
            await ws.accept()
            self._connections.append(ws)
            logger.info("WebSocket client connected (%d total)", len(self._connections))

            try:
                # Send current state on connect
                await ws.send_json({
                    "type": "status",
                    "state": "IDLE",
                    "message": "Ready. What would you like me to do?",
                })

                while True:
                    data = await ws.receive_json()
                    await self._handle_ws_message(data)

            except WebSocketDisconnect:
                logger.info("WebSocket client disconnected")
            except Exception as e:
                logger.error("WebSocket error: %s", e)
            finally:
                if ws in self._connections:
                    self._connections.remove(ws)

    async def _handle_ws_message(self, data: dict[str, Any]) -> None:
        """Route incoming WebSocket messages."""
        msg_type = data.get("type")

        if msg_type == "message" and self._message_handler:
            content = data.get("content", "")
            if content.strip():
                await self._message_handler(content)

        elif msg_type == "cancel" and self._message_handler:
            await self._message_handler("/stop")

        elif msg_type == "confirm_response" and self._message_handler:
            approved = data.get("approved", False)
            await self._message_handler("/yes" if approved else "/cancel")

    async def send(self, message: dict[str, Any]) -> None:
        """Broadcast a message to all connected WebSocket clients."""
        disconnected = []
        for ws in self._connections:
            try:
                await ws.send_json(message)
            except Exception:
                disconnected.append(ws)

        for ws in disconnected:
            self._connections.remove(ws)

    async def send_status(self, state: str, message: str) -> None:
        await self.send({"type": "status", "state": state, "message": message})

    async def send_progress(self, step: int, total: int, action: str) -> None:
        await self.send({
            "type": "progress",
            "step": step,
            "total": total,
            "action": action,
        })

    async def send_response(self, content: str, screenshot_b64: str | None = None) -> None:
        msg: dict[str, Any] = {"type": "response", "content": content}
        if screenshot_b64:
            msg["screenshot"] = screenshot_b64
        await self.send(msg)

    async def send_error(self, message: str) -> None:
        await self.send({"type": "error", "message": message})

    async def send_confirmation(self, message: str, plan_id: str) -> None:
        await self.send({
            "type": "confirm",
            "message": message,
            "plan_id": plan_id,
        })

    async def start(self) -> None:
        """Start the web server (non-blocking, for use within asyncio)."""
        import uvicorn

        config = uvicorn.Config(
            self._app,
            host=self.host,
            port=self.port,
            log_level="warning",
        )
        server = uvicorn.Server(config)
        await server.serve()

    @property
    def connection_count(self) -> int:
        return len(self._connections)
