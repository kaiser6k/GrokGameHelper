from io import BytesIO

from PIL import Image

from grok_game_helper.webhook import send_help_request


def test_help_saves_locally_when_no_webhook(runtime, tmp_path):
    runtime.root = tmp_path
    result = runtime.ask_for_help("Where is the chest?")
    assert result["saved"] is True
    assert result["sent"] is False
    assert (tmp_path / "data" / "captures").exists()
    saved = list((tmp_path / "data" / "captures").glob("help-*.jpg"))
    assert saved
    image = Image.open(BytesIO(saved[0].read_bytes()))
    assert image.format == "JPEG"


def test_help_request_without_url_writes_note(tmp_path):
    result = send_help_request(
        webhook_url="",
        webhook_secret="",
        question="Need a hint",
        png_bytes=b"fakepng",
        status={"mode": "coach"},
        root=tmp_path,
    )
    assert result["saved"] is True
    notes = list((tmp_path / "data" / "captures").glob("help-*.txt"))
    assert notes
    assert "Need a hint" in notes[0].read_text(encoding="utf-8")
