"""MTG Arena cards, live frame buffer, new bridge endpoints, and corner HUD."""

from __future__ import annotations

import ast
import time
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from grok_game_helper.capture import StaticCapturer
from grok_game_helper.frame_buffer import FrameBuffer
from grok_game_helper.games import detect_game, get_card_index
from grok_game_helper.hud import HudModel
from grok_game_helper.webhook import extract_reply_text

SRC = Path(__file__).resolve().parents[1] / "src" / "grok_game_helper"


def test_detects_mtga_by_process_and_title():
    assert detect_game("", "MTGA.exe")["id"] == "mtga"
    assert detect_game("MTGA", "")["label"] == "MTGA"
    assert detect_game("Magic: The Gathering Arena", "")["id"] == "mtga"
    assert detect_game("Some Other Game", "other.exe") is None


def test_card_database_loads_and_lookup_is_fast():
    index = get_card_index()
    assert len(index) >= 4000
    started = time.perf_counter()
    exact = index.search("Academy Drake", 5)
    prefix = index.search("Academy", 10)
    fuzzy = index.search("Acadmy Drake", 5)
    elapsed_ms = (time.perf_counter() - started) * 1000
    assert exact and exact[0]["name"] == "Academy Drake"
    assert any(card["name"].startswith("Academy") for card in prefix)
    assert fuzzy and fuzzy[0]["name"] == "Academy Drake"
    assert elapsed_ms < 50  # well under a millisecond each after the index is warm; loose bound for slow CI
    card = exact[0]
    for field in ("name", "mana_cost", "type_line", "rules_text", "set", "url"):
        assert field in card


def test_question_mentions_attach_card_context(runtime):
    runtime.title_provider = lambda: "Magic: The Gathering Arena"
    context = runtime.game_context_for("What does Academy Drake do?")
    assert context is not None
    assert context["game"] == "mtga"
    assert any(card["name"] == "Academy Drake" for card in context["cards"])
    runtime.title_provider = lambda: "Notepad"
    runtime.process_provider = lambda: ""
    assert runtime.game_context_for("What does Academy Drake do?") is None


def test_common_word_card_needs_capital_or_quotes(runtime):
    runtime.title_provider = lambda: "MTGA"
    plain = runtime.game_context_for("that spell was a shock to me")
    quoted = runtime.game_context_for('should I cast "Shock"?')
    assert plain is not None and not any(card["name"] == "Shock" for card in plain["cards"])
    assert quoted is not None and any(card["name"] == "Shock" for card in quoted["cards"])


class _Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class _CountingCapturer(StaticCapturer):
    def __init__(self) -> None:
        super().__init__(width=1600, height=900)
        self.grabs = 0

    def grab_image(self, target: str = "screen"):
        self.grabs += 1
        return Image.new("RGB", (self.width, self.height), self.color)

    def capture_png(self, max_width=None, target="screen") -> bytes:
        self.grabs += 1
        return super().capture_png(max_width=max_width, target=target)


def test_frame_buffer_caches_and_skips_unchanged_encode():
    clock = _Clock()
    capturer = _CountingCapturer()
    buf = FrameBuffer(capturer, lambda: "Magic: The Gathering Arena", clock=clock)
    first = buf.capture_now()
    assert first["width"] == 1280
    assert first["jpeg"][:2] == b"\xff\xd8"
    assert buf.encodes == 1
    clock.now += 0.2
    second = buf.capture_now()
    assert second["reused_encoding"] is True
    assert buf.encodes == 1
    assert buf.unchanged_skips == 1
    assert buf.captures == 2
    fresh = buf.get_fresh(1000)
    assert fresh is not None
    clock.now += 2.0
    assert buf.get_fresh(1000) is None
    meta = buf.latest_metadata()
    assert meta["has_frame"] is True
    assert meta["active_window"] == "Magic: The Gathering Arena"


def test_persistent_capturer_reuses_mss(monkeypatch):
    import mss
    from grok_game_helper.capture import ScreenCapturer

    created = {"n": 0}

    class FakeShot:
        size = (64, 48)
        rgb = bytes([10, 20, 30]) * (64 * 48)

    class FakeMss:
        monitors = [{}, {"left": 0, "top": 0, "width": 64, "height": 48}]

        def grab(self, monitor):
            return FakeShot()

        def close(self):
            pass

    def factory():
        created["n"] += 1
        return FakeMss()

    monkeypatch.setattr(mss, "mss", factory)
    if hasattr(mss, "MSS"):
        monkeypatch.setattr(mss, "MSS", factory)
    capturer = ScreenCapturer()
    capturer.capture_image(image_format="jpeg")
    capturer.capture_image(image_format="jpeg")
    assert created["n"] == 1
    assert capturer.instances_created == 1


def test_screenshot_prefer_cached_returns_jpeg(client, auth_header, runtime):
    runtime.frames.capture_now()
    response = client.get("/screenshot?prefer_cached=true", headers=auth_header)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/jpeg")
    assert response.content[:2] == b"\xff\xd8"
    plain = client.get("/screenshot", headers=auth_header)
    assert plain.status_code == 200
    assert plain.headers["content-type"].startswith("image/png")


def test_live_endpoints_toggle_and_report(client, auth_header, runtime):
    status = client.get("/stream/latest", headers=auth_header)
    assert status.status_code == 200
    assert status.json()["live_enabled"] is False
    turned = client.post("/live", headers=auth_header, json={"enabled": True, "interval_ms": 750})
    assert turned.status_code == 200
    body = turned.json()
    assert body["live_enabled"] is True
    assert body["interval_ms"] == 750
    again = client.get("/live/status", headers=auth_header)
    assert again.json()["live_enabled"] is True
    off = client.post("/live", headers=auth_header, json={"enabled": False})
    assert off.json()["live_enabled"] is False
    runtime.frames.stop()


def test_mtga_card_endpoint(client, auth_header):
    denied = client.get("/games/mtga/cards?q=Academy")
    assert denied.status_code in {401, 403}
    response = client.get("/games/mtga/cards?q=Academy%20Drake&limit=5", headers=auth_header)
    assert response.status_code == 200
    body = response.json()
    assert body["database_count"] >= 4000
    assert body["cards"][0]["name"] == "Academy Drake"


def test_help_snapshot_uses_fresh_cache(runtime):
    runtime.frames.capture_now()
    snap = runtime.capture_help_snapshot()
    assert snap["cached"] is True
    assert snap["media_type"] == "image/jpeg"


class _Resp:
    def __init__(self, payload, content_type="application/json"):
        self._payload = payload
        self.headers = {"content-type": content_type}
        self.text = payload if isinstance(payload, str) else ""

    def json(self):
        if isinstance(self._payload, str):
            raise ValueError("not json")
        return self._payload


def test_webhook_instant_reply_extraction():
    assert extract_reply_text(_Resp({"reply": "Play the land first."})) == "Play the land first."
    assert extract_reply_text(_Resp({"tip": "Attack with the drake."})) == "Attack with the drake."
    assert extract_reply_text(_Resp({"overlay_text": "Hold priority."})) == "Hold priority."
    assert extract_reply_text(_Resp({"message": "ok"})) == ""
    assert extract_reply_text(_Resp({"data": {"message": "Cast Shock."}})) == "Cast Shock."


def test_ask_for_help_shows_webhook_reply_in_hud(runtime, monkeypatch):
    runtime.settings["webhook_url"] = "https://example.invalid/hook"

    def fake_send(**kwargs):
        return {"ok": True, "sent": True, "saved": False, "message": "Sent to Grok Bot.", "reply": "Block with the Drake."}

    monkeypatch.setattr("grok_game_helper.runtime.send_help_request", fake_send)
    runtime.ask_for_help("what now?")
    snap = runtime.hud.snapshot()
    assert snap["status"] == "reply"
    assert snap["answer"] == "Block with the Drake."
    assert snap["view"] == "expanded"


def test_hud_state_machine_without_tk():
    hud = HudModel("top-right")
    assert hud.snapshot()["view"] == "pill"
    assert hud.snapshot()["status"] == "idle"
    hud.hotkey()
    assert hud.snapshot()["view"] == "expanded"
    hud.thinking("what should I play?")
    assert hud.snapshot()["status"] == "thinking"
    hud.reply("Play Academy Drake.")
    assert hud.snapshot()["status"] == "reply"
    assert hud.snapshot()["answer"] == "Play Academy Drake."
    hud.collapse()
    assert hud.snapshot()["view"] == "pill"
    hud.set_live(True)
    hud.clear_answer()
    assert hud.snapshot()["status"] == "live"
    hud.set_corner("bottom-left")
    assert hud.snapshot()["corner"] == "bottom-left"


def test_settings_test_connection_runs_off_ui_thread():
    tree = ast.parse((SRC / "ui.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "SettingsDialog":
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == "_test":
                    source = ast.unparse(item)
                    assert "threading.Thread" in source
                    assert "httpx.get" in source
                    return
    raise AssertionError("SettingsDialog._test not found")
