def test_status_requires_password(client):
    response = client.get("/status")
    assert response.status_code == 401


def test_status_rejects_wrong_password(client):
    response = client.get("/status", headers={"Authorization": "Bearer wrong-token"})
    assert response.status_code == 401


def test_status_accepts_helper_password(client, auth_header):
    response = client.get("/status", headers=auth_header)
    assert response.status_code == 200
    assert response.json()["ok"] is True


def test_overlay_and_actions_require_password(client):
    assert client.post("/overlay", json={"tip": "Look here"}).status_code == 401
    assert client.post("/overlay/clear").status_code == 401
    assert client.post("/actions", json={"actions": [{"type": "wait", "seconds": 0}]}).status_code == 401
    assert client.get("/screenshot").status_code == 401
