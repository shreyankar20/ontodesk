import os
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

# Ontology files the editor is tried on, statement by statement. The bundled examples always run; set
# ONTODESK_TEST_CORPUS to more files or folders (separated like PATH) to try your own. They are only read, and
# copied to a temp folder before anything is edited.
def _corpus() -> list[Path]:
    found = sorted((Path(__file__).resolve().parent / "fixtures").glob("*.ttl"))
    for item in filter(None, os.environ.get("ONTODESK_TEST_CORPUS", "").split(os.pathsep)):
        p = Path(item).expanduser()
        found += sorted(p.glob("*.ttl")) if p.is_dir() else [p] if p.is_file() else []
    return found


REAL = _corpus()

XSD = "http://www.w3.org/2001/XMLSchema#"


def ox_parse(text: str, base: str = "http://test.local/doc"):
    """Reference parser (Oxigraph) producing the viewer's tuple shape."""
    import pyoxigraph as ox
    out = []
    for q in ox.parse(input=text.encode("utf-8"), format=ox.RdfFormat.TURTLE, base_iri=base):
        s, p, o = q.subject, q.predicate, q.object
        sk = "_:" + s.value if isinstance(s, ox.BlankNode) else s.value
        if isinstance(o, ox.Literal):
            lang = o.language or ""
            dt = "" if lang or o.datatype.value == XSD + "string" else o.datatype.value
            out.append((sk, p.value, None, (o.value, lang, dt)))
        else:
            out.append((sk, p.value, "_:" + o.value if isinstance(o, ox.BlankNode) else o.value, None))
    return out


@pytest.fixture
def real_copies(tmp_path):
    """Copies of the corpus files in a temp folder: tests never touch the originals."""
    out = []
    for p in REAL:
        dst = tmp_path / p.name
        shutil.copyfile(p, dst)
        out.append(dst)
    return out
