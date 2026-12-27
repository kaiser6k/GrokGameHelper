from grok_game_helper.bridge import create_app, make_uvicorn_config


def test_uvicorn_config_disables_default_logging(runtime):
    app = create_app(runtime)
    config = make_uvicorn_config(app, host="127.0.0.1", port=8770)
    assert config.log_config is None
    assert config.access_log is False
