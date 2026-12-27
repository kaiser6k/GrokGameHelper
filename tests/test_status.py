def test_starts_in_coach_only_mode(client, auth_header, runtime):
    assert runtime.state.mode == "coach"
    payload = client.get("/status", headers=auth_header).json()
    assert payload["mode"] == "coach"
    assert payload["mode_label"] == "Coach Only — Safe for all games"
    assert payload["emergency_stop"] is False
    assert payload["ask_before_acting"] is False
    assert payload["active_window_title"] == "Test Game"
    assert payload["screen"] == {"width": 1920, "height": 1080}
    assert payload["overlay_active"] is False


def test_control_mode_label(client, auth_header, runtime):
    runtime.enable_control()
    payload = client.get("/status", headers=auth_header).json()
    assert payload["mode"] == "control"
    assert payload["mode_label"] == "Controls ON — Single-player only"


def test_emergency_stop_shows_in_status(client, auth_header, runtime):
    runtime.enable_control()
    runtime.emergency_stop()
    payload = client.get("/status", headers=auth_header).json()
    assert payload["mode"] == "coach"
    assert payload["emergency_stop"] is True
