import time


def test_overlay_tip_and_highlights(client, auth_header):
    response = client.post(
        "/overlay",
        headers=auth_header,
        json={
            "tip": "Open the map",
            "duration_sec": 8,
            "highlights": [
                {"type": "circle", "x": 0.5, "y": 0.5, "radius": 0.04, "color": "yellow"},
                {"type": "box", "x": 100, "y": 120, "width": 80, "height": 40, "normalized": False},
                {"type": "arrow", "x": 10, "y": 10, "x2": 80, "y2": 90, "normalized": False},
                {"type": "label", "x": 200, "y": 220, "text": "Chest", "number": 1, "normalized": False},
            ],
        },
    )
    assert response.status_code == 200
    overlay = response.json()["overlay"]
    assert overlay["active"] is True
    assert overlay["tip"] == "Open the map"
    assert len(overlay["highlights"]) == 4
    circle = overlay["highlights"][0]
    assert circle["x"] == 960
    assert circle["y"] == 540

    status = client.get("/status", headers=auth_header).json()
    assert status["overlay_active"] is True


def test_overlay_clear(client, auth_header):
    client.post("/overlay", headers=auth_header, json={"tip": "Hello"})
    cleared = client.post("/overlay/clear", headers=auth_header)
    assert cleared.status_code == 200
    assert cleared.json()["overlay"]["active"] is False
    status = client.get("/status", headers=auth_header).json()
    assert status["overlay_active"] is False


def test_overlay_rejects_bad_highlight(client, auth_header):
    response = client.post(
        "/overlay",
        headers=auth_header,
        json={"highlights": [{"type": "sparkle", "x": 10, "y": 10}]},
    )
    assert response.status_code == 422


def test_overlay_rejects_offscreen_pixel(client, auth_header):
    response = client.post(
        "/overlay",
        headers=auth_header,
        json={"highlights": [{"type": "circle", "x": 5000, "y": 10, "radius": 8, "normalized": False}]},
    )
    assert response.status_code == 422


def test_overlay_auto_clears_after_timeout(client, auth_header):
    response = client.post(
        "/overlay",
        headers=auth_header,
        json={"tip": "Short tip", "duration_sec": 0.5},
    )
    assert response.status_code == 200
    time.sleep(0.65)
    status = client.get("/status", headers=auth_header).json()
    assert status["overlay_active"] is False


def test_overlay_requires_tip_or_highlight(client, auth_header):
    response = client.post("/overlay", headers=auth_header, json={})
    assert response.status_code == 422
