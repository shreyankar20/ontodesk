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
