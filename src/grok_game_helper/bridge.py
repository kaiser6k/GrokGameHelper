"""Local HTTP bridge so Grok Bot can see the screen and send coaching tips."""

from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response

from grok_game_helper.actions import ActionError
from grok_game_helper.capture import CaptureError
from grok_game_helper.overlay import OverlayError
from grok_game_helper.runtime import HelperRuntime


def _tokens_match(given: str, expected: str) -> bool:
    left = hashlib.sha256(given.encode("utf-8")).digest()
    right = hashlib.sha256(expected.encode("utf-8")).digest()
    return hmac.compare_digest(left, right)


def _read_body_sync(request: Request) -> bytes:
    """Read a request body from a sync endpoint (runs in the thread pool)."""
    from anyio.from_thread import run as run_async_from_thread

    return run_async_from_thread(request.body)


def _read_json_sync(request: Request) -> Any:
    """Read and parse a JSON body from a sync endpoint (runs in the thread pool)."""
    return json.loads(_read_body_sync(request))


def create_app(runtime: HelperRuntime) -> FastAPI:
    app = FastAPI(title="Grok Game Helper", docs_url=None, redoc_url=None)

    def require_token(authorization: str | None = Header(default=None)) -> None:
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(status_code=401, detail="A helper password is required.")
        token = authorization.split(" ", 1)[1].strip()
        if not token or not _tokens_match(token, runtime.token):
            raise HTTPException(status_code=401, detail="That helper password is not right.")

    @app.exception_handler(ActionError)
    async def action_error_handler(_request: Request, exc: ActionError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"ok": False, "detail": exc.message})

    @app.exception_handler(OverlayError)
    async def overlay_error_handler(_request: Request, exc: OverlayError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"ok": False, "detail": str(exc)})

    @app.exception_handler(CaptureError)
    async def capture_error_handler(_request: Request, exc: CaptureError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"ok": False, "detail": str(exc)})

    @app.get("/status")
    def status(_auth: None = Depends(require_token)) -> dict[str, Any]:
        return runtime.status_payload()

    @app.get("/screenshot")
    def screenshot(
        _auth: None = Depends(require_token),
        max_width: int | None = Query(default=None, ge=16, le=7680),
        target: str = Query(default="screen"),
        format: str = Query(default="png"),
        encoding: str = Query(default="bytes"),
        prefer_cached: bool = Query(default=False),
        max_age_ms: int | None = Query(default=None, ge=0, le=600000),
        accept: str | None = Header(default=None),
    ) -> Response:
        wants_json = encoding.lower() in {"json", "base64"} or (
            accept is not None and "application/json" in accept.lower() and encoding.lower() == "bytes" and format.lower() == "json"
        )
        image_format = "jpeg" if format.lower() in {"jpg", "jpeg"} else "png"
        if format.lower() == "json" or wants_json:
            return JSONResponse(
                runtime.capture_json(
                    max_width=max_width,
                    target=target,
                    image_format=image_format,
                    prefer_cached=prefer_cached,
                    max_age_ms=max_age_ms,
                )
            )
        data, media = runtime.capture_image(
            max_width=max_width,
            target=target,
            image_format=image_format,
            prefer_cached=prefer_cached,
            max_age_ms=max_age_ms,
        )
        return Response(content=data, media_type=media)

    @app.post("/overlay")
    async def overlay(request: Request, _auth: None = Depends(require_token)) -> dict[str, Any]:
        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Send the tip as JSON.") from exc
        if not isinstance(body, dict):
            raise HTTPException(status_code=422, detail="Send the tip as a JSON object.")
        return runtime.show_overlay(body)

    @app.post("/overlay/clear")
    def overlay_clear(_auth: None = Depends(require_token)) -> dict[str, Any]:
        return runtime.clear_overlay()

    @app.post("/actions")
    def actions(request: Request, _auth: None = Depends(require_token)) -> JSONResponse:
        # A regular def runs in FastAPI's thread pool, so action waits do not
        # block the event loop or delay /screenshot, /overlay, and /stop.
        try:
            body = _read_json_sync(request)
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Send the actions as JSON.") from exc
        result = runtime.run_actions(body)
        status_code = 202 if result.get("waiting_for_confirmation") else 200
        if result.get("cancelled"):
            status_code = 409
        return JSONResponse(status_code=status_code, content=result)

    @app.post("/actions/confirm")
    def actions_confirm(_auth: None = Depends(require_token)) -> dict[str, Any]:
        return runtime.confirm_actions()

    @app.post("/actions/cancel")
    def actions_cancel(_auth: None = Depends(require_token)) -> dict[str, Any]:
        return runtime.cancel_pending_actions()

    @app.get("/stream/latest")
    def stream_latest(_auth: None = Depends(require_token)) -> dict[str, Any]:
        info = runtime.frames.latest_metadata()
        game = runtime.detected_game()
        if not info.get("detected_game") and game:
            info["detected_game"] = game
        info["hud"] = runtime.hud.snapshot()
        return info

    @app.get("/live/status")
    def live_status(_auth: None = Depends(require_token)) -> dict[str, Any]:
        return stream_latest()

    @app.post("/live")
    def live(request: Request, _auth: None = Depends(require_token)) -> dict[str, Any]:
        body: Any = {}
        try:
            raw = _read_body_sync(request)
            if raw:
                body = json.loads(raw)
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Send the Live Watch setting as JSON.") from exc
        if not isinstance(body, dict):
            raise HTTPException(status_code=422, detail="Send a JSON object.")
        if "enabled" in body:
            enabled = bool(body.get("enabled"))
        elif "live" in body:
            enabled = bool(body.get("live"))
        else:
            enabled = not runtime.frames.enabled
        interval = body.get("interval_ms")
        return runtime.set_live(enabled, int(interval) if interval is not None else None)

    @app.get("/games/mtga/cards")
    def mtga_cards(
        _auth: None = Depends(require_token),
        q: str = Query(default=""),
        limit: int = Query(default=10, ge=1, le=50),
    ) -> dict[str, Any]:
        return runtime.search_mtga_cards(q, limit)

    @app.get("/games/detect")
    def games_detect(_auth: None = Depends(require_token)) -> dict[str, Any]:
        return {
            "ok": True,
            "active_window_title": runtime.title_provider(),
            "detected_game": runtime.detected_game(),
        }

    @app.post("/stop")
    def stop(_auth: None = Depends(require_token)) -> dict[str, Any]:
        return runtime.emergency_stop()

    return app


def make_uvicorn_config(app: Any, host: str, port: int) -> Any:
    import uvicorn

    return uvicorn.Config(
        app,
        host=host,
        port=port,
        log_level="warning",
        access_log=False,
        log_config=None,
    )


def start_bridge_server(runtime: HelperRuntime) -> Any:
    import threading

    import uvicorn

    app = create_app(runtime)
    config = make_uvicorn_config(
        app,
        host=str(runtime.settings["bind_host"]),
        port=int(runtime.settings["bridge_port"]),
    )
    server = uvicorn.Server(config)

    def _run() -> None:
        try:
            runtime.state.set_bridge_status(False, "Starting…")
            server.run()
        except Exception as exc:
            runtime.state.set_bridge_status(False, f"Could not start: {exc}")
        finally:
            if runtime.state.snapshot()["bridge_running"]:
                runtime.state.set_bridge_status(False, "Stopped")

    thread = threading.Thread(target=_run, name="grok-helper-bridge", daemon=True)
    thread.start()

    def _watch_ready() -> None:
        import time

        for _ in range(50):
            if getattr(server, "started", False):
                runtime.state.set_bridge_status(True, "Ready")
                return
            if not thread.is_alive():
                runtime.state.set_bridge_status(False, "Could not start the helper link.")
                return
            time.sleep(0.1)
        if thread.is_alive():
            runtime.state.set_bridge_status(True, "Ready")

    threading.Thread(target=_watch_ready, name="grok-helper-bridge-ready", daemon=True).start()
    return server
