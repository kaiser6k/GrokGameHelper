"""Tests for the speed improvements: single-pass capture, JPEG help requests,
shared webhook client, non-blocking /actions, and capture-before-show."""

from __future__ import annotations

import ast
import asyncio
import base64
import inspect
import threading
import time
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from grok_game_helper import webhook
from grok_game_helper.bridge import create_app
from grok_game_helper.capture import HELP_MAX_WIDTH, ScreenCapturer, StaticCapturer

SRC = Path(__file__).resolve().parents[1] / "src" / "grok_game_helper"


# ---------------------------------------------------------------- capture

class _FakeShot:
    def __init__(self, width: int, height: int) -> None:
        self.size = (width, height)
        self.rgb = bytes([90, 140, 200]) * (width * height)


class _FakeMss:
    monitors = [{}, {"left": 0, "top": 0, "width": 2560, "height": 1440}]

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def grab(self, monitor):
        return _FakeShot(2560, 1440)


@pytest.fixture
def fake_mss(monkeypatch):
    import mss

    monkeypatch.setattr(mss, "mss", lambda: _FakeMss())
    if hasattr(mss, "MSS"):
        monkeypatch.setattr(mss, "MSS", lambda: _FakeMss())


@pytest.fixture
def saved_formats(monkeypatch):
    formats: list[str | None] = []
    original = Image.Image.save

    def spy(self, fp, format=None, **kwargs):
        formats.append(format)
        return original(self, fp, format=format, **kwargs)

    monkeypatch.setattr(Image.Image, "save", spy)
    return formats


def test_jpeg_with_resize_encodes_once_without_png(fake_mss, saved_formats):
    data, media = ScreenCapturer().capture_image(max_width=1280, image_format="jpeg")
    assert media == "image/jpeg"
    assert saved_formats == ["JPEG"]
    image = Image.open(BytesIO(data))
    assert image.format == "JPEG"
    assert image.size == (1280, 720)


def test_png_still_works_when_requested(fake_mss, saved_formats):
    data, media = ScreenCapturer().capture_image(max_width=1280, image_format="png")
    assert media == "image/png"
    assert saved_formats == ["PNG"]
    image = Image.open(BytesIO(data))
    assert image.format == "PNG"
    assert image.size == (1280, 720)


def test_screenshot_endpoint_jpeg_resize_is_single_pass(client, auth_header, runtime, saved_formats, monkeypatch):
    runtime.capturer = ScreenCapturer()
    import mss

    monkeypatch.setattr(mss, "mss", lambda: _FakeMss())
    if hasattr(mss, "MSS"):
        monkeypatch.setattr(mss, "MSS", lambda: _FakeMss())
    response = client.get(
        "/screenshot",
        headers=auth_header,
        params={"format": "jpeg", "max_width": 1280},
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/jpeg")
    assert saved_formats == ["JPEG"]
    assert Image.open(BytesIO(response.content)).size == (1280, 720)


def test_screenshot_endpoint_default_is_still_png(client, auth_header):
    response = client.get("/screenshot", headers=auth_header)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/png")
    assert Image.open(BytesIO(response.content)).format == "PNG"


# ---------------------------------------------------------------- help snapshot

class _WideCapturer(StaticCapturer):
    def __init__(self) -> None:
        super().__init__(width=2560, height=1440)


def test_help_snapshot_is_resized_jpeg(runtime):
    runtime.capturer = _WideCapturer()
    snapshot = runtime.capture_help_snapshot()
    assert snapshot["media_type"] == "image/jpeg"
    image = Image.open(BytesIO(snapshot["image_bytes"]))
    assert image.format == "JPEG"
    assert image.width == HELP_MAX_WIDTH == 1600
    assert "active_window_title" in snapshot["status"]
    assert runtime.capturer.calls[-1]["image_format"] == "jpeg"


def test_ask_for_help_uses_prepared_snapshot_without_recapturing(runtime, tmp_path):
    runtime.root = tmp_path
    runtime.capturer = _WideCapturer()
    snapshot = runtime.capture_help_snapshot()
    calls_before = len(runtime.capturer.calls)
    result = runtime.ask_for_help("Where am I?", snapshot=snapshot)
    assert result["saved"] is True
    assert len(runtime.capturer.calls) == calls_before


# ---------------------------------------------------------------- webhook payload

def test_help_payload_has_jpeg_fields_and_legacy_alias():
    payload = webhook.build_help_payload("Help", b"\xff\xd8jpegdata", {"mode": "coach"})
    encoded = base64.b64encode(b"\xff\xd8jpegdata").decode("ascii")
    assert payload["source"] == "grok-game-helper"
    assert payload["question"] == "Help"
    assert payload["screenshot_base64"] == encoded
    assert payload["screenshot_mime_type"] == "image/jpeg"
    assert payload["screenshot_jpeg_base64"] == encoded
    assert payload["screenshot_png_base64"] == encoded
    assert payload["status"] == {"mode": "coach"}


class _FakeResponse:
    def __init__(self, status_code: int = 200) -> None:
        self.status_code = status_code


class _FakeClient:
    instances: list["_FakeClient"] = []

    def __init__(self) -> None:
        self.posts: list[dict] = []
        self.is_closed = False
        _FakeClient.instances.append(self)

    def post(self, url, json=None, headers=None, timeout=None):
        self.posts.append({"url": url, "json": json, "headers": headers, "timeout": timeout})
        return _FakeResponse(200)

    def close(self) -> None:
        self.is_closed = True


def test_webhook_reuses_one_http_client(monkeypatch):
    import httpx

    webhook.close_http_client()
    _FakeClient.instances = []
    monkeypatch.setattr(httpx, "Client", _FakeClient)
    try:
        for _ in range(3):
            result = webhook.send_help_request(
                webhook_url="https://example.invalid/hook",
                webhook_secret="secret",
                question="Hi",
                image_bytes=b"jpeg",
                status={},
            )
            assert result["sent"] is True
        ping = webhook.test_webhook("https://example.invalid/hook", "")
        assert ping["ok"] is True
        assert len(_FakeClient.instances) == 1
        posts = _FakeClient.instances[0].posts
        assert len(posts) == 4
        body = posts[0]["json"]
        assert body["screenshot_mime_type"] == "image/jpeg"
        assert body["screenshot_base64"] == base64.b64encode(b"jpeg").decode("ascii")
        assert posts[0]["headers"]["Authorization"] == "Bearer secret"
    finally:
        webhook.close_http_client()
    assert _FakeClient.instances[0].is_closed


# ---------------------------------------------------------------- /actions

def test_actions_endpoint_is_sync_so_it_runs_in_threadpool(runtime):
    app = create_app(runtime)
    endpoint = None
    for route in app.routes:
        if getattr(route, "path", None) == "/actions" and "POST" in getattr(route, "methods", set()):
            endpoint = route.endpoint
    assert endpoint is not None
    assert not inspect.iscoroutinefunction(endpoint)


def test_actions_do_not_block_other_requests(runtime, auth_header):
    import httpx

    runtime.enable_control()
    app = create_app(runtime)

    async def scenario():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
            started = time.perf_counter()
            actions = asyncio.create_task(
                ac.post(
                    "/actions",
                    headers=auth_header,
                    json={"actions": [{"type": "wait", "seconds": 1.5}]},
                )
            )
            await asyncio.sleep(0.2)
            status = await ac.get("/status", headers=auth_header)
            overlay = await ac.post("/overlay", headers=auth_header, json={"tip": "Still responsive"})
            status_elapsed = time.perf_counter() - started
            actions_response = await actions
            return status, overlay, status_elapsed, actions_response

    status, overlay, status_elapsed, actions_response = asyncio.run(scenario())
    assert status.status_code == 200
    assert overlay.status_code == 200
    assert actions_response.status_code == 200
    # If /actions blocked the event loop, /status would wait for the 1.5 s wait.
    assert status_elapsed < 1.0


def test_actions_invalid_json_still_returns_400(client, auth_header, runtime):
    runtime.enable_control()
    response = client.post(
        "/actions",
        headers={**auth_header, "Content-Type": "application/json"},
        content=b"{not json",
    )
    assert response.status_code == 400


# ---------------------------------------------------------------- capture before show

def _method_source(class_name: str, method_name: str) -> str:
    tree = ast.parse((SRC / "ui.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == method_name:
                    return ast.unparse(item)
    raise AssertionError(f"{class_name}.{method_name} not found")


def test_hotkey_and_tray_help_open_corner_hud_not_big_window():
    hotkey = _method_source("CompanionApp", "_ask_from_hotkey")
    tray = _method_source("CompanionApp", "_ask_from_tray")
    assert "hud.expand" in hotkey
    assert "hud.expand" in tray
    assert "show_window" not in hotkey
    assert "show_window" not in tray
    assert "_ask_and_raise_window" not in hotkey
    assert "_ask_and_raise_window" not in tray


def test_hud_question_captures_on_worker_before_send():
    source = _method_source("CompanionApp", "send_hud_question")
    capture_at = source.index("capture_help_snapshot")
    send_at = source.index("ask_for_help")
    assert capture_at < send_at
    assert "threading.Thread" in source
    assert "show_window" not in source
    # Runtime sets HUD thinking only after the help lock is acquired, so a
    # busy reply cannot overwrite the in-flight question.
    assert "hud.thinking" not in source
