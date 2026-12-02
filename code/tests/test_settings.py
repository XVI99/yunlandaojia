from agent import settings


def test_secret_file_and_environment_precedence(tmp_path, monkeypatch):
    token_file = tmp_path / 'key'
    token_file.write_text(' file-token\n', encoding='utf-8')
    monkeypatch.setenv('EXAMPLE_KEY_FILE', str(token_file))
    assert settings.secret('EXAMPLE_KEY') == 'file-token'
    monkeypatch.setenv('EXAMPLE_KEY', 'explicit-env')
    assert settings.secret('EXAMPLE_KEY') == 'explicit-env'
    monkeypatch.setenv('EXAMPLE_KEY', '')
    assert settings.secret('EXAMPLE_KEY') == ''


def test_config_fallback_and_missing_key(monkeypatch):
    monkeypatch.setattr(settings, 'CONFIG', {'EXAMPLE_CONFIG_ONLY': 'local-token', 'EMPTY_KEY': None})
    assert settings.secret('EXAMPLE_CONFIG_ONLY') == 'local-token'
    assert settings.secret('NO_SUCH_CONFIG_KEY') == ''
    assert settings.secret('EMPTY_KEY') == ''
