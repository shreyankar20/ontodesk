"""The desktop window shows a start page at once; the app comes up behind it."""

from ontodesk import __version__, desktop


class Window:
    def __init__(self):
        self.url, self.html = None, None

    def load_url(self, url):
        self.url = url

    def load_html(self, html):
        self.html = html


def test_start_page_says_it_is_starting_and_which_version():
    page = desktop.start_page()
    assert "Starting…" in page and f"Version {__version__}" in page and "could not start" not in page
    assert "http" not in page.replace("http-equiv", "")          # nothing is fetched: it shows before any server runs


def test_the_app_is_shown_when_it_is_up(monkeypatch, tmp_path):
    monkeypatch.setenv("ONTODESK_DATA_DIR", str(tmp_path))
    monkeypatch.setattr("ontodesk.main.start_up", lambda *a, **k: None)
    monkeypatch.setattr("ontodesk.data.bundled.start", lambda *a, **k: None)
    monkeypatch.setattr(desktop, "serve", lambda port: None)
    w = Window()
    desktop.boot(w)
    assert w.url.startswith("http://127.0.0.1:") and w.html is None


def test_a_start_that_fails_is_told(monkeypatch, tmp_path):
    monkeypatch.setenv("ONTODESK_DATA_DIR", str(tmp_path))

    def broken(*a, **k):
        raise RuntimeError("The shelf <A> is full")
    monkeypatch.setattr("ontodesk.main.start_up", broken)
    w = Window()
    desktop.boot(w)
    assert w.url is None and "could not start" in w.html and "The shelf &lt;A&gt; is full" in w.html


def test_the_download_mark_is_taken_off_the_apps_own_dlls(tmp_path, monkeypatch):
    (tmp_path / "pythonnet" / "runtime").mkdir(parents=True)
    dll, other = tmp_path / "pythonnet" / "runtime" / "Python.Runtime.dll", tmp_path / "catalogue.txt"
    dll.write_bytes(b"x")
    other.write_bytes(b"x")
    asked = []

    def remove(path):
        asked.append(path)
        if "catalogue" in path:
            raise AssertionError("only DLLs are touched")
    monkeypatch.setattr(desktop.os, "remove", remove)
    assert desktop.clear_download_mark(tmp_path) == 1 and asked == [f"{dll}:Zone.Identifier"]
    monkeypatch.setattr(desktop.os, "remove", lambda path: (_ for _ in ()).throw(OSError("no such stream")))
    assert desktop.clear_download_mark(tmp_path) == 0            # no mark, or no right to change it: the start goes on
