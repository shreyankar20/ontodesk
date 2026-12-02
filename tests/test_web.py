"""The page's scripts share one scope (there is no build step), so a name declared at the top of two files
stops the second file from loading at all. This catches that before a browser does."""
import re
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "src" / "ontodesk" / "web"
DECL = re.compile(r"^(?:async\s+)?(?:const|let|var|class|function\*?)\s+([A-Za-z_$][\w$]*)", re.M)


def shared_scripts():
    page = (WEB / "index.html").read_text(encoding="utf-8")
    for src in re.findall(r'<script src="/static/(js/[\w.]+)', page):
        text = (WEB / "static" / src).read_text(encoding="utf-8")
        if "\n(() => {" not in text:                 # files wrapped in a function keep their names to themselves
            yield src, text


def test_no_name_is_declared_at_the_top_of_two_scripts():
    seen, twice = {}, []
    for src, text in shared_scripts():
        for name in DECL.findall(text):
            if name in seen:
                twice.append(f"{name}: {seen[name]} and {src}")
            seen[name] = src
    assert len(seen) > 100 and not twice, twice


def test_every_script_and_style_of_the_page_exists():
    page = (WEB / "index.html").read_text(encoding="utf-8")
    for ref in re.findall(r'(?:src|href)="/static/([\w./-]+)', page):
        assert (WEB / "static" / ref).is_file(), ref


def test_inspector_sections_do_not_reuse_the_start_screen_class():
    """`.empty` is the start screen: it is laid over the whole graph. A section of the Inspector that carried
    that class covered the graph and swallowed every click, so the app seemed frozen."""
    css = (WEB / "static" / "css" / "app.css").read_text(encoding="utf-8")
    assert re.search(r"^\.empty\{[^}]*position:absolute", css, re.M)          # the start screen still works this way
    inspector = (WEB / "static" / "js" / "inspector.js").read_text(encoding="utf-8")
    assert "' empty'" not in inspector and '" empty"' not in inspector
