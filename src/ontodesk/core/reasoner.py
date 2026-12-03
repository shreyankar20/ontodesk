"""An OWL reasoner for the open files: is the ontology consistent, which classes can never have a member, and
what follows from what is written.

The reasoning is done by ELK or HermiT, run through ROBOT, a Java program. The desktop app and the Docker image
bring Java and ROBOT with them. The files are handed over as one ontology; nothing is ever written back: what
the reasoner finds is shown, not saved."""

from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

from rdflib import Graph, Literal, URIRef
from rdflib.namespace import OWL, RDF, RDFS

from ontodesk.core.model import Model
from ontodesk.core.store import ApiError

REASONERS = [["elk", "ELK (fast, simpler OWL)"], ["hermit", "HermiT (complete, slower)"]]
TIMEOUT_S = 300
EXPLAINED = 20                                   # how many unsatisfiable classes get a reason spelled out
LISTED = 500
_LINK = re.compile(r"\[([^\]]*)\]\(([^)]*)\)")
XSD = "http://www.w3.org/2001/XMLSchema#"
# The kinds of value OWL 2 knows. A reasoner stops at any other (xsd:date is the usual one), so for reasoning
# such values are handed over as plain text; what follows about classes and members is not changed by that.
_OWL_DATATYPES = {XSD + n for n in (
    "string normalizedString token language Name NCName NMTOKEN boolean hexBinary base64Binary anyURI dateTime dateTimeStamp decimal integer "
    "nonNegativeInteger nonPositiveInteger positiveInteger negativeInteger long int short byte unsignedLong unsignedInt unsignedShort unsignedByte float double").split()}


def find() -> tuple[str, str] | None:
    """(java, robot.jar): from the files that come with the desktop app, or as named by the environment."""
    from ontodesk.data import bundled
    home = bundled.runtime()
    if home is not None:
        java = home / "jre" / "bin" / ("java.exe" if sys.platform == "win32" else "java")
        if java.is_file() and (home / "robot.jar").is_file():
            return str(java), str(home / "robot.jar")
    jar = os.environ.get("ONTODESK_ROBOT_JAR")
    java = os.environ.get("ONTODESK_JAVA") or shutil.which("java")
    return (java, jar) if jar and java and Path(jar).is_file() else None


def _robot(tool: tuple[str, str], args: list[str], cwd: str) -> tuple[int, str]:
    try:
        done = subprocess.run([tool[0], "-Xmx2g", "-jar", tool[1], *args], cwd=cwd, capture_output=True, text=True, timeout=TIMEOUT_S,
                              stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired as err:
        raise ApiError(504, "reasoner", f"The reasoner did not finish within {TIMEOUT_S // 60} minutes. Try ELK, which is faster.") from err
    except OSError as err:
        raise ApiError(500, "reasoner", f"The reasoner could not be started: {err}") from err
    return done.returncode, (done.stdout or "") + (done.stderr or "")


def _explanations(text: str) -> list[dict]:
    """What `robot explain` wrote: per conclusion, the statements that together lead to it."""
    out, cur = [], None
    for line in text.splitlines():
        if line.startswith("# "):
            break                                # the summary sections that follow the explanations
        if line.startswith("## "):
            links = _LINK.findall(line)
            cur = {"iri": links[0][1] if links else "", "because": []}
            out.append(cur)
        elif cur is not None and line.strip().startswith("- "):
            cur["because"].append(_LINK.sub(lambda m_: m_.group(1), line.strip()[2:]))
    return out


def _tool(reasoner: str) -> tuple[str, str]:
    if reasoner not in [r[0] for r in REASONERS]:
        raise ApiError(422, "bad_request", "Unknown reasoner.")
    tool = find()
    if tool is None:
        raise ApiError(501, "no_reasoner", "The reasoner is not part of this installation. See docs/RUN.md.")
    return tool


def _hand_over(m: Model, tmp: str) -> set[str]:
    """Write the open files as one ontology for the reasoner (in.ttl). Returns the kinds of value it was given as plain text."""
    given, plain = Graph(), set()
    for s_, p_, o in m.graph:
        if p_ == OWL.imports:                    # what is imported is either open as well, or not at hand: the reasoner must not go and fetch it
            continue
        if isinstance(o, Literal) and o.datatype is not None and str(o.datatype).startswith(XSD) and str(o.datatype) not in _OWL_DATATYPES:
            plain.add(str(o.datatype))
            o = Literal(str(o))
        elif isinstance(o, URIRef) and str(o).startswith(XSD) and str(o) not in _OWL_DATATYPES:
            plain.add(str(o))
            o = RDFS.Literal                     # as the kind of value a property takes
        given.add((s_, p_, o))
    given.serialize(destination=str(Path(tmp) / "in.ttl"), format="turtle")
    return plain


_WORD = {"subclass": "SubClassOf", "equivalent": "EquivalentTo", "type": "Type"}
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_\-]*$")


def why(m: Model, reasoner: str, kind: str, a: str, b: str) -> dict:
    """The written statements one inferred statement follows from."""
    tool = _tool(reasoner)
    if kind not in _WORD:
        raise ApiError(422, "bad_request", "Unknown kind of statement.")
    names, prefixes = [], []
    for i, iri in enumerate((a, b)):             # the reasoner takes names in the short form prefix:name
        found = _NAME.search(iri)
        if not found or found.start() == 0:
            raise ApiError(422, "bad_request", f"{m.display(iri)} has a name the reasoner cannot be asked about.")
        names.append(f"w{i}:{found.group(0)}")
        prefixes += ["--prefix", f"w{i}: {iri[:found.start()]}"]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        _hand_over(m, tmp)
        code, said = _robot(tool, ["explain", "--reasoner", reasoner, "--input", "in.ttl", *prefixes, "--axiom", f"{names[0]} {_WORD[kind]} {names[1]}",
                                   "--max", "1", "--explanation", "why.md"], tmp)
        path = Path(tmp) / "why.md"
        found = _explanations(path.read_text(encoding="utf-8")) if code == 0 and path.is_file() else []
    if (not found or not found[0]["because"]) and kind == "type" and getattr(m.R.get(a), "kind", "") in ("class", "property"):
        raise ApiError(422, "reasoner", f"{m.display(a)} is used both as a {m.R[a].kind} and as a member of a class, and the reasoner cannot be asked about such a term. "
                                         "Look at the properties used on it: a domain or range can make it a member of a class.")
    if not found or not found[0]["because"]:
        lines = [x.strip() for x in said.splitlines() if x.strip() and not x.startswith("Use the ") and " ERROR " not in x]
        raise ApiError(502, "reasoner", "The reasoner gave no reason for this." + (" It said: " + " ".join(lines[-3:])[:300] if lines else ""))
    return {"because": found[0]["because"]}


def run(m: Model, reasoner: str = "elk") -> dict:
    tool = _tool(reasoner)
    asserted = m.graph
    started = time.monotonic()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        plain = _hand_over(m, tmp)
        code, said = _robot(tool, ["reason", "--reasoner", reasoner, "--input", "in.ttl", "--create-new-ontology", "true",
                                   "--axiom-generators", "SubClass EquivalentClass ClassAssertion", "--output", "out.ttl"], tmp)
        result = {"reasoner": reasoner, "consistent": True, "unsatisfiable": [], "explanations": [], "subclasses": [], "equivalent": [], "types": []}
        if code != 0:
            unsat = re.findall(r"unsatisfiable:\s*(\S+)", said)
            inconsistent = "inconsistent" in said.lower()
            if not unsat and not inconsistent:
                errors = [line.split(" - ", 1)[-1] for line in said.splitlines() if " ERROR " in line] or said.strip().splitlines()[-3:]
                raise ApiError(502, "reasoner", "The reasoner stopped: " + " ".join(errors)[:500])
            result.update(consistent=not inconsistent, unsatisfiable=unsat[:LISTED], unsatisfiableCount=len(unsat))
            mode = ["-M", "inconsistency"] if inconsistent else ["-M", "unsatisfiability", "-u", "all" if len(unsat) <= EXPLAINED else "root"]
            try:                                 # why: worth having, never worth failing for
                ecode, esaid = _robot(tool, ["explain", "--reasoner", reasoner, "--input", "in.ttl", *mode, "--explanation", "why.md"], tmp)
                if ecode == 0:
                    result["explanations"] = _explanations((Path(tmp) / "why.md").read_text(encoding="utf-8"))[:EXPLAINED]
                else:                            # the reasoner could not work on the ontology at all: its own words say more than "inconsistent"
                    lines = [x.strip() for x in esaid.splitlines() if x.strip() and not x.startswith("Use the ") and " ERROR " not in x]
                    result["note"] = "The reasoner could not explain this. It said: " + " ".join(lines[-4:])[:400]
            except (ApiError, OSError):
                pass
        else:
            inferred = Graph().parse(str(Path(tmp) / "out.ttl"), format="turtle")
            named = lambda *ts: all(isinstance(t, URIRef) for t in ts)       # noqa: E731
            subs = sorted((str(s), str(o)) for s, o in inferred.subject_objects(RDFS.subClassOf)
                          if named(s, o) and o != OWL.Thing and s != OWL.Nothing and s != o and (s, RDFS.subClassOf, o) not in asserted)
            pairs = {tuple(sorted((str(s), str(o)))) for s, o in inferred.subject_objects(OWL.equivalentClass)
                     if named(s, o) and s != o and (s, OWL.equivalentClass, o) not in asserted and (o, OWL.equivalentClass, s) not in asserted}
            types = sorted((str(s), str(o)) for s, o in inferred.subject_objects(RDF.type)
                           if named(s, o) and not str(o).startswith(str(OWL)) and (s, RDF.type, o) not in asserted)
            result.update(subclasses=[list(p) for p in subs[:LISTED]], subclassCount=len(subs), equivalent=[list(p) for p in sorted(pairs)[:LISTED]],
                          types=[list(p) for p in types[:LISTED]], typeCount=len(types))
    if plain:
        result["plain"] = sorted("xsd:" + d[len(XSD):] for d in plain)
    result["seconds"] = round(time.monotonic() - started, 1)
    names = {iri for key in ("unsatisfiable",) for iri in result[key]} | {i for key in ("subclasses", "equivalent", "types") for pair in result[key] for i in pair} \
        | {e["iri"] for e in result["explanations"]}
    result["names"] = {iri: m.display(iri) for iri in names if iri}
    return result
