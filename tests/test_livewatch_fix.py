"""Live Watch pile-up fix, single-flight help, 30 s timeout, real errors,
sharper help screenshots, and MTG Arena game_context."""

from __future__ import annotations

import inspect
import threading
import time
from io import BytesIO
from pathlib import Path

import httpx
import pytest
from PIL import Image

from grok_game_helper import webhook
from grok_game_helper.capture import HELP_JPEG_QUALITY, HELP_MAX_WIDTH, StaticCapturer
from grok_game_helper.frame_buffer import LIVE_JPEG_QUALITY, LIVE_MAX_WIDTH, FrameBuffer
from grok_game_helper.games import detect_game

SRC = Path(__file__).resolve().parents[1] / "src" / "grok_game_helper"


class _WideCapturer(StaticCapturer):
    def __init__(self) -> None:
        super().__init__(width=2560, height=1440)

    def grab_image(self, target: str = "screen"):
        return Image.new("RGB", (self.width, self.height), self.color)


class _Resp:
    def __init__(self, status_code: int) -> None:
        self.status_code = status_code
        self.headers = {"content-type": "application/json"}
        self.text = ""

    def json(self):
        return {}


class _Client:
    def __init__(self, status_code: int = 200, error: Exception | None = None) -> None:
        self.status_code = status_code
        self.error = error
        self.timeouts: list[float] = []
        self.is_closed = False

    def post(self, url, json=None, headers=None, timeout=None):
        self.timeouts.append(timeout)
        if self.error is not None:
            raise self.error
        return _Resp(self.status_code)

    def close(self) -> None:
        self.is_closed = True


def _send(client, monkeypatch, tmp_path, **kwargs):
    monkeypatch.setattr(webhook, "get_http_client", lambda: client)
    return webhook.send_help_request(
        webhook_url="https://example.invalid/hook",
        webhook_secret="",
        question="What should I play?",
        image_bytes=b"\xff\xd8jpeg",
        status={"mode": "coach"},
        root=tmp_path,
        **kwargs,
    )


# ---------------------------------------------------------------- timeout


def test_default_help_timeout_is_30_seconds():
    default = inspect.signature(webhook.send_help_request).parameters["timeout"].default
    assert default == 30.0
    assert webhook.DEFAULT_HELP_TIMEOUT_SEC == 30.0


def test_help_request_uses_30s_timeout_and_keeps_timeout_configurable(monkeypatch, tmp_path):
    client = _Client(200)
    result = _send(client, monkeypatch, tmp_path)
    assert result["sent"] is True
    assert client.timeouts == [30.0]

    custom = _Client(200)
    _send(custom, monkeypatch, tmp_path, timeout=12.5)
    assert custom.timeouts == [12.5]


# ---------------------------------------------------------------- real errors


@pytest.mark.parametrize("status_code", [401, 404, 429, 500, 502, 503])
def test_http_error_status_is_reported(monkeypatch, tmp_path, status_code):
    result = _send(_Client(status_code), monkeypatch, tmp_path)
    assert result["ok"] is False
    assert result["sent"] is False
    assert result["saved"] is True
    assert result["error"] == f"HTTP {status_code}"
    assert result["message"] == f"Could not reach Grok Bot (HTTP {status_code}). The picture was saved on this PC."
    assert Path(result["path"]).exists()


def test_timeout_reason_is_reported(monkeypatch, tmp_path):
    result = _send(_Client(error=httpx.ReadTimeout("slow")), monkeypatch, tmp_path)
    assert result["ok"] is False
    assert result["error"] == "timed out after 30s"
    assert result["message"] == "Could not reach Grok Bot (timed out after 30s). The picture was saved on this PC."


def test_custom_timeout_is_named_in_timeout_reason(monkeypatch, tmp_path):
    result = _send(_Client(error=httpx.ConnectTimeout("slow")), monkeypatch, tmp_path, timeout=45.0)
    assert result["error"] == "timed out after 45s"


def test_connection_error_reason_is_reported(monkeypatch, tmp_path):
    result = _send(_Client(error=httpx.ConnectError("refused")), monkeypatch, tmp_path)
    assert result["ok"] is False
    assert result["error"] == "connection failed"
    assert "connection failed" in result["message"]


def test_failure_reason_does_not_leak_webhook_address(monkeypatch, tmp_path):
    secret_url = "https://example.invalid/hook/very-secret-path"
    monkeypatch.setattr(webhook, "get_http_client", lambda: _Client(error=httpx.ConnectError(secret_url)))
    result = webhook.send_help_request(
        webhook_url=secret_url,
        webhook_secret="top-secret",
        question="hi",
        image_bytes=b"jpeg",
        status={},
        root=tmp_path,
    )
    assert "very-secret-path" not in result["message"]
    assert "top-secret" not in result["message"]


# ---------------------------------------------------------------- single flight


def test_second_ask_for_help_while_busy_returns_immediately(runtime, monkeypatch):
    runtime.settings["webhook_url"] = "https://example.invalid/hook"
    started = threading.Event()
    release = threading.Event()
    calls: list[str] = []

    def fake_send(**kwargs):
        calls.append(kwargs["question"])
        started.set()
        assert release.wait(5)
        return {"ok": True, "sent": True, "saved": False, "message": "Sent to Grok Bot.", "reply": "Play a land."}

    monkeypatch.setattr("grok_game_helper.runtime.send_help_request", fake_send)
    first: dict = {}

    def run_first() -> None:
        first.update(runtime.ask_for_help("first"))

    thread = threading.Thread(target=run_first)
    thread.start()
    try:
        assert started.wait(5)
        t0 = time.perf_counter()
        busy = runtime.ask_for_help("second")
        elapsed = time.perf_counter() - t0
        assert elapsed < 1.0
        assert busy["ok"] is False
        assert busy["busy"] is True
        assert busy["sent"] is False
        assert busy["message"] == "Already waiting on Grok Bot. Please wait for the current reply."
        assert calls == ["first"]
        # The busy reply must not wipe the in-flight "thinking" state.
        assert runtime.hud.snapshot()["status"] == "thinking"
    finally:
        release.set()
        thread.join(5)
    assert first["sent"] is True

    # After the first reply, help works again.
    again = runtime.ask_for_help("third")
    assert again["sent"] is True
    assert calls == ["first", "third"]


def test_help_lock_is_released_after_an_error(runtime, monkeypatch):
    def boom(**kwargs):
        raise RuntimeError("capture failed")

    monkeypatch.setattr("grok_game_helper.runtime.send_help_request", boom)
    with pytest.raises(RuntimeError):
        runtime.ask_for_help("first")
    assert runtime._help_lock.acquire(blocking=False)
    runtime._help_lock.release()


# ---------------------------------------------------------------- live watch stays local


def test_live_watch_never_posts_to_webhook(runtime, monkeypatch):
    posts: list[str] = []

    def fake_send(**kwargs):
        posts.append("sent")
        return {"ok": True, "sent": True, "saved": False, "message": "Sent to Grok Bot."}

    monkeypatch.setattr("grok_game_helper.runtime.send_help_request", fake_send)
    monkeypatch.setattr(webhook, "send_help_request", fake_send)
    runtime.set_live(True, interval_ms=250)
    try:
        deadline = time.monotonic() + 3.0
        while runtime.frames.captures < 3 and time.monotonic() < deadline:
            time.sleep(0.05)
        assert runtime.frames.captures >= 3
    finally:
        runtime.set_live(False)
        runtime.frames.stop()
    assert posts == []
    source = (SRC / "frame_buffer.py").read_text(encoding="utf-8")
    assert "send_help_request" not in source
    assert "import webhook" not in source and "from grok_game_helper.webhook" not in source
    assert "httpx" not in source
    assert ".post(" not in source


# ---------------------------------------------------------------- sharper screenshots


def test_help_screenshot_defaults_are_1600_and_quality_88():
    assert HELP_MAX_WIDTH == 1600
    assert HELP_JPEG_QUALITY == 88
    assert LIVE_MAX_WIDTH == 1600
    assert LIVE_JPEG_QUALITY == 88


def _jpeg_quality_tables(data: bytes):
    image = Image.open(BytesIO(data))
    image.load()
    return image.quantization


def test_fresh_help_snapshot_is_1600_wide_quality_88(runtime):
    runtime.capturer = _WideCapturer()
    snapshot = runtime.capture_help_snapshot(use_cache=False)
    assert snapshot["cached"] is False
    image = Image.open(BytesIO(snapshot["image_bytes"]))
    assert image.format == "JPEG"
    assert image.width == 1600

    from grok_game_helper.capture import encode_image

    reference, _ = encode_image(Image.new("RGB", (1600, 900), (40, 120, 200)), image_format="jpeg", quality=88)
    lower, _ = encode_image(Image.new("RGB", (1600, 900), (40, 120, 200)), image_format="jpeg", quality=80)
    assert _jpeg_quality_tables(snapshot["image_bytes"]) == _jpeg_quality_tables(reference)
    assert _jpeg_quality_tables(snapshot["image_bytes"]) != _jpeg_quality_tables(lower)


def test_cached_live_frame_used_for_help_is_1600_quality_88(runtime):
    wide = _WideCapturer()
    runtime.capturer = wide
    runtime.frames.capturer = wide
    runtime.frames.capture_now()
    snapshot = runtime.capture_help_snapshot()
    assert snapshot["cached"] is True
    image = Image.open(BytesIO(snapshot["image_bytes"]))
    assert image.width == 1600
    from grok_game_helper.capture import encode_image

    reference, _ = encode_image(Image.new("RGB", (1600, 900), (40, 120, 200)), image_format="jpeg", quality=88)
    assert _jpeg_quality_tables(snapshot["image_bytes"]) == _jpeg_quality_tables(reference)


# ---------------------------------------------------------------- game_context


def _record_send(monkeypatch):
    seen: list[dict] = []

    def fake_send(**kwargs):
        seen.append(kwargs)
        return {"ok": True, "sent": True, "saved": False, "message": "Sent to Grok Bot."}

    monkeypatch.setattr("grok_game_helper.runtime.send_help_request", fake_send)
    return seen


def test_game_context_attached_for_fresh_capture(runtime, monkeypatch):
    runtime.title_provider = lambda: "Magic: The Gathering Arena"
    runtime.capturer = _WideCapturer()
    seen = _record_send(monkeypatch)
    runtime.ask_for_help("What does Academy Drake do?")
    context = seen[-1]["game_context"]
    assert context is not None
    assert context["game"] == "mtga"
    assert any(card["name"] == "Academy Drake" for card in context["cards"])


def test_game_context_attached_for_cached_frame(runtime, monkeypatch):
    runtime.title_provider = lambda: "Magic: The Gathering Arena"
    wide = _WideCapturer()
    runtime.capturer = wide
    runtime.frames.capturer = wide
    runtime.frames.capture_now()
    snapshot = runtime.capture_help_snapshot()
    assert snapshot["cached"] is True
    assert snapshot["game_context"] is not None
    assert snapshot["game_context"]["game"] == "mtga"
    seen = _record_send(monkeypatch)
    runtime.ask_for_help("what now?", snapshot=snapshot)
    context = seen[-1]["game_context"]
    assert context is not None
    assert context["game"] == "mtga"


def test_game_context_kept_from_snapshot_when_window_changes(runtime, monkeypatch):
    runtime.title_provider = lambda: "Magic: The Gathering Arena"
    runtime.capturer = _WideCapturer()
    snapshot = runtime.capture_help_snapshot(use_cache=False)
    assert snapshot["game_context"]["game"] == "mtga"
    # The helper window or another app becomes active before the send.
    runtime.title_provider = lambda: "Grok Game Helper"
    runtime.process_provider = lambda: ""
    snapshot["status"] = dict(snapshot["status"], active_window_title="Grok Game Helper", detected_game=None)
    seen = _record_send(monkeypatch)
    runtime.ask_for_help("what now?", snapshot=snapshot)
    assert seen[-1]["game_context"] is not None
    assert seen[-1]["game_context"]["game"] == "mtga"


def test_no_game_context_for_other_games(runtime, monkeypatch):
    runtime.title_provider = lambda: "Notepad"
    runtime.process_provider = lambda: "notepad.exe"
    seen = _record_send(monkeypatch)
    runtime.ask_for_help("help")
    assert seen[-1]["game_context"] is None


def _card_names(context: dict | None) -> list[str]:
    if not context:
        return []
    return [card["name"] for card in context.get("cards") or []]


def _follow_runtime_title(runtime) -> None:
    """Keep Live Watch metadata on the same window title the runtime reports."""
    runtime.frames.title_provider = lambda: runtime.title_provider()


def test_fallback_rebuilds_cards_from_the_real_question(runtime, monkeypatch):
    runtime.title_provider = lambda: "Magic: The Gathering Arena"
    runtime.capturer = _WideCapturer()
    snapshot = runtime.capture_help_snapshot(use_cache=False)
    assert snapshot["game_context"]["game"] == "mtga"
    assert snapshot["game_context"]["cards"] == []
    # Helper window takes focus before the send, so current status is no longer MTGA.
    runtime.title_provider = lambda: "Grok Game Helper"
    runtime.process_provider = lambda: ""
    snapshot["status"] = dict(snapshot["status"], active_window_title="Grok Game Helper", detected_game=None)
    seen = _record_send(monkeypatch)
    runtime.ask_for_help("What does Academy Drake do?", snapshot=snapshot)
    context = seen[-1]["game_context"]
    assert context is not None
    assert context["game"] == "mtga"
    assert "Academy Drake" in _card_names(context)


def test_cached_frame_fallback_attaches_cards_named_in_the_question(runtime, monkeypatch):
    runtime.title_provider = lambda: "Magic: The Gathering Arena"
    _follow_runtime_title(runtime)
    wide = _WideCapturer()
    runtime.capturer = wide
    runtime.frames.capturer = wide
    runtime.frames.capture_now()
    # Snapshot happens after the HUD or helper window is already focused.
    runtime.title_provider = lambda: "Grok Game Helper"
    runtime.process_provider = lambda: ""
    snapshot = runtime.capture_help_snapshot()
    assert snapshot["cached"] is True
    assert snapshot["status"]["detected_game"] is None
    assert snapshot["game_context"]["game"] == "mtga"
    seen = _record_send(monkeypatch)
    runtime.ask_for_help("What does Academy Drake do?", snapshot=snapshot)
    context = seen[-1]["game_context"]
    assert context is not None
    assert context["game"] == "mtga"
    assert "Academy Drake" in _card_names(context)


def test_ask_for_help_without_snapshot_keeps_cards_after_focus_switch(runtime, monkeypatch):
    runtime.title_provider = lambda: "Magic: The Gathering Arena"
    _follow_runtime_title(runtime)
    wide = _WideCapturer()
    runtime.capturer = wide
    runtime.frames.capturer = wide
    runtime.frames.capture_now()
    runtime.title_provider = lambda: "Grok Game Helper"
    runtime.process_provider = lambda: ""
    seen = _record_send(monkeypatch)
    runtime.ask_for_help("What does Academy Drake do?")
    context = seen[-1]["game_context"]
    assert context is not None
    assert context["game"] == "mtga"
    assert "Academy Drake" in _card_names(context)


def test_cached_help_uses_the_frame_that_was_sent_not_later_metadata(runtime, monkeypatch):
    runtime.title_provider = lambda: "Magic: The Gathering Arena"
    _follow_runtime_title(runtime)
    wide = _WideCapturer()
    runtime.capturer = wide
    runtime.frames.capturer = wide
    runtime.frames.capture_now()
    runtime.title_provider = lambda: "Grok Game Helper"
    runtime.process_provider = lambda: ""

    real_get_fresh = runtime.frames.get_fresh

    def get_fresh_then_replace_latest(max_age_ms=1000):
        frame = real_get_fresh(max_age_ms)
        # A later Live Watch tick can replace the cache after this frame was chosen.
        if runtime.frames._frame is not None:
            runtime.frames._frame = dict(runtime.frames._frame)
            runtime.frames._frame["detected_game"] = None
            runtime.frames._frame["active_window"] = "Notepad"
        return frame

    monkeypatch.setattr(runtime.frames, "get_fresh", get_fresh_then_replace_latest)
    snapshot = runtime.capture_help_snapshot()
    assert snapshot["cached"] is True
    assert snapshot["game_context"] is not None
    assert snapshot["game_context"]["game"] == "mtga"
    assert snapshot["cached_frame"]["detected_game"]["id"] == "mtga"
    seen = _record_send(monkeypatch)
    runtime.ask_for_help("What does Academy Drake do?", snapshot=snapshot)
    context = seen[-1]["game_context"]
    assert context["game"] == "mtga"
    assert "Academy Drake" in _card_names(context)


def test_unchanged_pixels_refresh_detected_game_when_window_changes():
    titles = {"value": "Magic: The Gathering Arena"}
    capturer = _WideCapturer()
    buf = FrameBuffer(
        capturer,
        lambda: titles["value"],
        lambda title: detect_game(title, ""),
    )
    first = buf.capture_now()
    assert first["detected_game"]["id"] == "mtga"
    titles["value"] = "Notepad"
    second = buf.capture_now()
    assert second["reused_encoding"] is True
    assert second["active_window"] == "Notepad"
    assert second["detected_game"] is None
    assert second["captured_game"]["id"] == "mtga"
    assert buf.latest_metadata()["detected_game"] is None


def test_help_keeps_mtga_cards_after_live_tick_with_helper_focused(runtime, monkeypatch):
    runtime.title_provider = lambda: "Magic: The Gathering Arena"
    _follow_runtime_title(runtime)
    wide = _WideCapturer()
    runtime.capturer = wide
    runtime.frames.capturer = wide
    runtime.frames.capture_now()
    runtime.title_provider = lambda: "Grok Game Helper"
    runtime.process_provider = lambda: ""
    reused = runtime.frames.capture_now()
    assert reused["reused_encoding"] is True
    assert reused["detected_game"] is None
    assert reused["captured_game"]["id"] == "mtga"
    seen = _record_send(monkeypatch)
    runtime.ask_for_help("What does Academy Drake do?")
    context = seen[-1]["game_context"]
    assert context is not None
    assert context["game"] == "mtga"
    assert "Academy Drake" in _card_names(context)


def test_busy_help_does_not_replace_the_in_flight_hud_question(runtime, monkeypatch):
    runtime.settings["webhook_url"] = "https://example.invalid/hook"
    started = threading.Event()
    release = threading.Event()

    def fake_send(**kwargs):
        started.set()
        assert release.wait(5)
        return {"ok": True, "sent": True, "saved": False, "message": "Sent to Grok Bot.", "reply": "Play a land."}

    monkeypatch.setattr("grok_game_helper.runtime.send_help_request", fake_send)
    thread = threading.Thread(target=lambda: runtime.ask_for_help("What does Academy Drake do?"))
    thread.start()
    try:
        assert started.wait(5)
        busy = runtime.ask_for_help("second question")
        assert busy["busy"] is True
        snap = runtime.hud.snapshot()
        assert snap["status"] == "thinking"
        assert snap["question"] == "What does Academy Drake do?"
    finally:
        release.set()
        thread.join(5)
