import pytest

from services.clipboard import ClipboardService
from services.files import FileOperationError, load_text, save_text, suggest_filename
from services.history import HistoryStore


# ------------------------------------------------------------------ saving / loading text
def test_save_and_load_roundtrip_with_unicode(tmp_path):
    text = "Line one\nSecond línea - 日本語 - Ünïcödé\n\nEnd"
    saved = save_text(tmp_path / "out.txt", text)
    assert saved == tmp_path / "out.txt"
    assert load_text(saved) == text


def test_save_adds_txt_extension(tmp_path):
    assert save_text(tmp_path / "result", "x").name == "result.txt"
    assert save_text(tmp_path / "result.dat", "x").name == "result.txt"


def test_save_overwrites_existing_file(tmp_path):
    p = tmp_path / "a.txt"
    save_text(p, "old")
    save_text(p, "new")
    assert load_text(p) == "new"
    assert [f.name for f in tmp_path.iterdir()] == ["a.txt"]      # no temp leftovers


def test_save_into_missing_folder(tmp_path):
    with pytest.raises(FileOperationError, match="does not exist"):
        save_text(tmp_path / "nope" / "a.txt", "x")


def test_save_permission_error_is_friendly(tmp_path, monkeypatch):
    def deny(*_a, **_k):
        raise PermissionError(13, "denied")
    monkeypatch.setattr("services.files.os.replace", deny)
    with pytest.raises(FileOperationError, match="Permission denied"):
        save_text(tmp_path / "a.txt", "x")
    assert not list(tmp_path.glob(".ocr-save-*"))


def test_load_errors(tmp_path):
    with pytest.raises(FileOperationError, match="does not exist"):
        load_text(tmp_path / "missing.txt")
    bad = tmp_path / "bin.txt"
    bad.write_bytes(b"\xff\xfe\x00\x80")
    with pytest.raises(FileOperationError, match="not a valid"):
        load_text(bad)


def test_suggest_filename():
    assert suggest_filename("My Scan (1).png") == "My_Scan_1.txt"
    assert suggest_filename("").startswith("ocr_") and suggest_filename("").endswith(".txt")


# ------------------------------------------------------------------ clipboard
class FakeClipboard:
    def __init__(self):
        self.value = ""

    def setText(self, t):
        self.value = t

    def text(self):
        return self.value


class BrokenClipboard:
    def setText(self, _t):
        raise RuntimeError("clipboard locked by another process")


def test_clipboard_copy_with_fake_backend():
    fake = FakeClipboard()
    res = ClipboardService(fake).copy_text("hello\nworld")
    assert res.ok and fake.value == "hello\nworld"


def test_clipboard_empty_text_is_reported():
    res = ClipboardService(FakeClipboard()).copy_text("")
    assert not res.ok and "no text" in res.error


def test_clipboard_failure_does_not_raise():
    res = ClipboardService(BrokenClipboard()).copy_text("x")
    assert not res.ok and "locked" in res.error


def test_clipboard_with_real_qt_clipboard(qapp):
    svc = ClipboardService()
    assert svc.copy_text("real clipboard test\nline 2").ok
    assert svc.read_text() == "real clipboard test\nline 2"


# ------------------------------------------------------------------ history
def test_history_add_list_delete_clear(tmp_path):
    store = HistoryStore(tmp_path / "h.db")
    a = store.add("first text", "eng", "a.png", 90.0)
    b = store.add("second text", "eng+fra", "Screen capture", None)
    entries = store.list()
    assert [e.text for e in entries] == ["second text", "first text"]     # newest first
    assert entries[0].language == "eng+fra" and entries[1].confidence == 90.0
    assert store.get(a).source == "a.png"
    store.delete(a)
    assert [e.id for e in store.list()] == [b]
    store.clear()
    assert store.count() == 0


def test_history_search_and_limit(tmp_path):
    store = HistoryStore(tmp_path / "h.db")
    for i in range(5):
        store.add(f"entry number {i} 100%", "eng", limit=3)
    assert store.count() == 3
    assert len(store.list("number 4")) == 1
    assert len(store.list("100%")) == 3          # % is escaped, not treated as a wildcard
    assert store.list("zzz") == []


def test_history_not_created_until_used(tmp_path):
    path = tmp_path / "sub" / "h.db"
    HistoryStore(path)
    assert not path.exists()
