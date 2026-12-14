import json

import pytest

from settings.config import DEFAULT_SHORTCUTS, Settings, SettingsError, SettingsManager, data_dir


def test_defaults_are_privacy_friendly():
    s = Settings()
    assert s.language == "eng"
    assert s.history_enabled is False
    assert s.psm == 3


def test_roundtrip_persists_values(tmp_path):
    mgr = SettingsManager(tmp_path / "s.json")
    s = Settings(language="eng+fra", psm=6, theme="dark", auto_copy=False, history_enabled=True)
    s.shortcuts["open_image"] = "Ctrl+Alt+O"
    mgr.save(s)
    loaded = SettingsManager(tmp_path / "s.json").load()
    assert (loaded.language, loaded.psm, loaded.theme, loaded.auto_copy, loaded.history_enabled) == \
           ("eng+fra", 6, "dark", False, True)
    assert loaded.shortcuts["open_image"] == "Ctrl+Alt+O"
    assert loaded.shortcuts["run_again"] == DEFAULT_SHORTCUTS["run_again"]


def test_missing_file_gives_defaults(tmp_path):
    mgr = SettingsManager(tmp_path / "nope" / "s.json")
    assert mgr.load() == Settings()
    assert mgr.load_warning == ""


def test_corrupt_file_is_backed_up_and_defaults_restored(tmp_path):
    path = tmp_path / "s.json"
    path.write_text("{ this is not json", encoding="utf-8")
    mgr = SettingsManager(path)
    assert mgr.load() == Settings()
    assert "damaged" in mgr.load_warning
    assert (tmp_path / "s.json.corrupt").exists()


def test_invalid_values_fall_back_to_defaults(tmp_path):
    path = tmp_path / "s.json"
    path.write_text(json.dumps({"psm": 99, "theme": "neon", "binarize": "magic", "ocr_timeout": -5,
                                "auto_copy": "yes", "language": "eng; rm -rf", "unknown_key": 1,
                                "shortcuts": {"open_image": 5, "bogus": "Ctrl+X"}}), encoding="utf-8")
    s = SettingsManager(path).load()
    assert s.psm == 3 and s.theme == "system" and s.binarize == "none"
    assert s.ocr_timeout == 5          # clamped into range
    assert s.auto_copy is True         # non-bool replaced by default
    assert s.language == "eng"         # unsafe language string rejected
    assert s.shortcuts == DEFAULT_SHORTCUTS


def test_non_object_json_is_treated_as_corrupt(tmp_path):
    path = tmp_path / "s.json"
    path.write_text("[1, 2, 3]", encoding="utf-8")
    mgr = SettingsManager(path)
    assert mgr.load() == Settings()
    assert mgr.load_warning


def test_save_failure_raises_settings_error(tmp_path, monkeypatch):
    mgr = SettingsManager(tmp_path / "s.json")

    def boom(*_a, **_k):
        raise PermissionError(13, "Permission denied")
    monkeypatch.setattr("settings.config.os.replace", boom)
    with pytest.raises(SettingsError):
        mgr.save(Settings())
    assert not list(tmp_path.glob("settings-*.tmp"))   # no temp file left behind


def test_data_dir_override(tmp_path, monkeypatch):
    monkeypatch.setenv("OFFLINE_OCR_HOME", str(tmp_path / "x"))
    assert data_dir() == tmp_path / "x"
