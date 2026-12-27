from grok_game_helper.config import load_settings, save_settings
from grok_game_helper.runtime import HelperRuntime
from grok_game_helper.capture import StaticCapturer
from grok_game_helper.input_backend import RecordingInputBackend
from grok_game_helper.coords import ScreenSize


def test_fresh_runtime_always_starts_in_coach_mode(tmp_path):
    save_settings(
        {
            "bridge_token": "abc",
            "ask_before_acting": True,
            "bridge_port": 8770,
            "bind_host": "127.0.0.1",
        },
        tmp_path,
    )
    runtime = HelperRuntime(
        root=tmp_path,
        capturer=StaticCapturer(),
        input_backend=RecordingInputBackend(),
        screen_provider=lambda: ScreenSize(1280, 720),
        title_provider=lambda: "Saved Game",
        persist=True,
    )
    assert runtime.state.mode == "coach"
    assert runtime.state.emergency_stop is False
    assert runtime.state.ask_before_acting is True
    loaded = load_settings(tmp_path)
    assert "mode" not in loaded
