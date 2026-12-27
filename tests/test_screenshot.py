from io import BytesIO

from PIL import Image


def test_screenshot_returns_png_bytes(client, auth_header):
    response = client.get("/screenshot", headers=auth_header)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/png")
    image = Image.open(BytesIO(response.content))
    assert image.size[0] > 0


def test_screenshot_json_and_resize(client, auth_header):
    response = client.get(
        "/screenshot",
        headers=auth_header,
        params={"format": "json", "max_width": 32},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["image_base64"]
    raw = __import__("base64").b64decode(payload["image_base64"])
    image = Image.open(BytesIO(raw))
    assert image.width <= 32


def test_screenshot_jpeg(client, auth_header):
    response = client.get("/screenshot", headers=auth_header, params={"format": "jpeg"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/jpeg")
