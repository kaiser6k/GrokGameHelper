from grok_game_helper.control_border import PILL_TEXT, border_snapshot, border_snapshot_from_state
from grok_game_helper.state import MODE_COACH, MODE_CONTROL


def test_border_hidden_in_coach_only(runtime):
    snap = border_snapshot_from_state(runtime.state.snapshot())
    assert runtime.state.mode == MODE_COACH
    assert snap["visible"] is False
    assert snap["pulsing"] is False
    assert snap["pill_text"] == ""


def test_border_visible_in_control_mode(runtime):
    runtime.enable_control()
    snap = border_snapshot_from_state(runtime.state.snapshot())
    assert snap["visible"] is True
    assert snap["pulsing"] is False
    assert snap["pill_text"] == PILL_TEXT
    assert snap["pill_text"] == "Grok in control — Press F12 to Stop"


def test_border_pulses_while_actions_run(runtime):
    runtime.enable_control()
    runtime.state.mark_action_running(True)
    snap = border_snapshot_from_state(runtime.state.snapshot())
    assert snap["visible"] is True
    assert snap["pulsing"] is True

    runtime.state.mark_action_running(False)
    idle = border_snapshot_from_state(runtime.state.snapshot())
    assert idle["visible"] is True
    assert idle["pulsing"] is False


def test_border_hides_immediately_on_emergency_stop(runtime):
    runtime.enable_control()
    runtime.state.mark_action_running(True)
    runtime.emergency_stop()
    snap = border_snapshot_from_state(runtime.state.snapshot())
    assert runtime.state.mode == MODE_COACH
    assert runtime.state.emergency_stop is True
    assert snap["visible"] is False
    assert snap["pulsing"] is False


def test_clearing_tips_keeps_control_border(runtime, client, auth_header):
    runtime.enable_control()
    shown = client.post("/overlay", headers=auth_header, json={"tip": "Look at the map"})
    assert shown.status_code == 200
    assert runtime.overlay.snapshot()["active"] is True

    cleared = client.post("/overlay/clear", headers=auth_header)
    assert cleared.status_code == 200
    assert runtime.overlay.snapshot()["active"] is False

    snap = border_snapshot_from_state(runtime.state.snapshot())
    assert runtime.state.mode == MODE_CONTROL
    assert snap["visible"] is True
    assert snap["pill_text"] == PILL_TEXT


def test_border_snapshot_helper_matches_mode_flags():
    hidden = border_snapshot(MODE_COACH, action_running=True, emergency_stop=False)
    assert hidden["visible"] is False
    shown = border_snapshot(MODE_CONTROL, action_running=False)
    assert shown["visible"] is True
    stopped = border_snapshot(MODE_CONTROL, action_running=True, emergency_stop=True)
    assert stopped["visible"] is False
