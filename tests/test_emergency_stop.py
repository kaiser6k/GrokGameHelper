import threading
import time


def test_emergency_stop_cancels_mid_sequence(client, auth_header, runtime, backend):
    runtime.enable_control()

    def stopper():
        time.sleep(0.12)
        runtime.emergency_stop()

    thread = threading.Thread(target=stopper)
    thread.start()
    response = client.post(
        "/actions",
        headers=auth_header,
        json={
            "actions": [
                {"type": "wait", "seconds": 0.4},
                {"type": "click", "x": 15, "y": 25, "normalized": False},
                {"type": "wait", "seconds": 0.4},
                {"type": "click", "x": 35, "y": 45, "normalized": False},
            ]
        },
    )
    thread.join()
    assert response.status_code == 409
    payload = response.json()
    assert payload["cancelled"] is True
    assert runtime.state.mode == "coach"
    assert runtime.state.emergency_stop is True
    click_events = [event for event in backend.events if event["type"] == "click"]
    assert click_events == []


def test_stop_endpoint_returns_to_coach_mode(client, auth_header, runtime):
    runtime.enable_control()
    response = client.post("/stop", headers=auth_header)
    assert response.status_code == 200
    assert response.json()["mode"] == "coach"
    later = client.post(
        "/actions",
        headers=auth_header,
        json={"actions": [{"type": "wait", "seconds": 0}]},
    )
    assert later.status_code == 403


def test_coach_mode_still_allows_overlay_after_stop(client, auth_header, runtime):
    runtime.enable_control()
    runtime.emergency_stop()
    response = client.post("/overlay", headers=auth_header, json={"tip": "You are safe"})
    assert response.status_code == 200
    assert response.json()["overlay"]["tip"] == "You are safe"
