def test_actions_forbidden_in_coach_mode(client, auth_header, backend):
    response = client.post(
        "/actions",
        headers=auth_header,
        json={"actions": [{"type": "click", "x": 100, "y": 120, "normalized": False}]},
    )
    assert response.status_code == 403
    assert backend.events == []


def test_actions_run_in_control_mode(client, auth_header, runtime, backend):
    runtime.enable_control()
    response = client.post(
        "/actions",
        headers=auth_header,
        json={
            "actions": [
                {"type": "move", "x": 0.5, "y": 0.5},
                {"type": "click"},
                {"type": "type_text", "text": "hi"},
                {"type": "key_press", "key": "enter"},
            ]
        },
    )
    assert response.status_code == 200
    assert response.json()["ok"] is True
    kinds = [event["type"] for event in backend.events]
    assert kinds[0] == "move"
    assert backend.events[0]["x"] == 960
    assert "click" in kinds
    assert {"type": "type_text", "text": "hi"} in backend.events
    assert {"type": "key_press", "key": "enter"} in backend.events


def test_actions_reject_unknown_type(client, auth_header, runtime):
    runtime.enable_control()
    response = client.post(
        "/actions",
        headers=auth_header,
        json={"actions": [{"type": "explode"}]},
    )
    assert response.status_code == 400


def test_actions_reject_offscreen_click(client, auth_header, runtime, backend):
    runtime.enable_control()
    response = client.post(
        "/actions",
        headers=auth_header,
        json={"actions": [{"type": "click", "x": 4000, "y": 10, "normalized": False}]},
    )
    assert response.status_code == 400
    assert backend.events == []


def test_ask_before_acting_waits_for_confirmation(client, auth_header, runtime, backend):
    runtime.enable_control()
    runtime.set_ask_before_acting(True)
    response = client.post(
        "/actions",
        headers=auth_header,
        json={"actions": [{"type": "click", "x": 20, "y": 30, "normalized": False}]},
    )
    assert response.status_code == 202
    assert response.json()["waiting_for_confirmation"] is True
    assert backend.events == []

    confirmed = client.post("/actions/confirm", headers=auth_header)
    assert confirmed.status_code == 200
    assert any(event["type"] == "click" for event in backend.events)


def test_blocked_system_hotkey(client, auth_header, runtime, backend):
    runtime.enable_control()
    response = client.post(
        "/actions",
        headers=auth_header,
        json={"actions": [{"type": "hotkey", "keys": ["ctrl", "alt", "delete"]}]},
    )
    assert response.status_code == 400
    assert backend.events == []
