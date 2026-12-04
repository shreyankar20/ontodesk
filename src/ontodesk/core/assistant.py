"""The assistant: a language model the app can ask, on the user's own computer or at an address they give.

It is off until switched on. Nothing the model says is applied by itself: what it proposes goes to a screen
where the user accepts, changes or rejects it. Every task is sized so that a small model can do it: one short
question at a time, with an answer in a fixed form that the app checks.

Two kinds of service are understood: Ollama (the usual way to run a model locally) and any service that speaks
the OpenAI chat format. The app ships no model."""

from __future__ import annotations

import ctypes
import json
import os
import platform
import re
import shutil
import subprocess
import threading
import urllib.error
import urllib.request

from ontodesk.core import store
from ontodesk.core.store import ApiError
from ontodesk.versions import workspace as wsmod

MODES = ("off", "local", "other")
LOCAL_URL = os.environ.get("ONTODESK_LLM_URL") or "http://localhost:11434"
TIMEOUT_S = 600
_NOT_CHAT = ("bert", "nomic-bert", "clip")           # families of models that turn text into numbers, not into answers
_pull = {"model": None, "status": "", "done": 0, "total": 0, "error": None, "running": False}


# ---------------------------------------------------------------- settings

def _path():
    return store.DRAFTS.dir.parent / "assistant.json"


def settings() -> dict:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    mode = data.get("mode") if data.get("mode") in MODES else "off"
    return {"mode": mode, "url": (data.get("url") or "").strip(), "model": (data.get("model") or "").strip(), "key": data.get("key") or ""}


def public() -> dict:
    s = settings()
    return {"mode": s["mode"], "url": s["url"] or (LOCAL_URL if s["mode"] != "other" else ""), "model": s["model"], "hasKey": bool(s["key"])}


def save(new: dict) -> dict:
    old = settings()
    mode = new.get("mode") if new.get("mode") in MODES else old["mode"]
    data = {"mode": mode, "url": (new.get("url") if new.get("url") is not None else old["url"]).strip().rstrip("/"),
            "model": (new.get("model") if new.get("model") is not None else old["model"]).strip(),
            "key": old["key"] if new.get("key") in (None, "") and not new.get("forgetKey") else (new.get("key") or "")}
    if mode == "other" and data["url"] and not re.match(r"^https?://", data["url"], re.I):
        raise ApiError(422, "bad_request", "The address must start with http:// or https://")
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    wsmod.atomic_write(path, json.dumps(data).encode("utf-8"))
    try:
        os.chmod(path, 0o600)                        # it may hold a key
    except OSError:
        pass
    return public()


def _context_path():
    if store.WORKSPACE.root is None:
        return None
    return store.WORKSPACE.root / wsmod.VERSIONS_DIR / "assistant-context.txt"


def context() -> str:
    """A few sentences about the organisation and its abbreviations, given to the model with every question."""
    p = _context_path()
    try:
        return p.read_text(encoding="utf-8").strip() if p else ""
    except OSError:
        return ""


def set_context(text: str) -> str:
    p = _context_path()
    if p is None:
        raise ApiError(400, "no_workspace", "The note needs a workspace.")
    p.parent.mkdir(parents=True, exist_ok=True)
    wsmod.atomic_write(p, text.strip()[:6000].encode("utf-8"))
    return context()


# ---------------------------------------------------------------- the computer

def _memory_gb() -> float | None:
    try:
        if os.name == "nt":
            class Mem(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong), ("avail", ctypes.c_ulonglong),
                            ("tp", ctypes.c_ulonglong), ("ap", ctypes.c_ulonglong), ("tv", ctypes.c_ulonglong), ("av", ctypes.c_ulonglong), ("ae", ctypes.c_ulonglong)]
            m = Mem()
            m.length = ctypes.sizeof(Mem)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.total / 2**30
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30
    except Exception:
        return None


def _graphics() -> dict | None:
    """A graphics card a model can run on: an NVIDIA card, or the shared memory of an Apple chip."""
    if platform.system() == "Darwin" and platform.machine() == "arm64":
        return {"name": "Apple chip", "memoryGb": None}
    exe = shutil.which("nvidia-smi")
    if exe:
        try:
            out = subprocess.run([exe, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip().splitlines()
            if out:
                name, mem = (out[0].split(",") + ["0"])[:2]
                return {"name": name.strip(), "memoryGb": round(float(mem) / 1024, 1)}
        except Exception:
            return None
    return None


def computer() -> dict:
    mem, gpu = _memory_gb(), _graphics()
    room = None if mem is None else max(mem * 0.5, mem - 8)      # what a model may take and leave the rest of the computer working
    if gpu and gpu.get("memoryGb"):
        room = max(room or 0, gpu["memoryGb"])
    tier = None if room is None else "small" if room < 9 else "medium" if room < 20 else "large"
    said = {"small": "A small model fits (about 5 GB). Good for naming and short definitions.", "medium": "A medium model fits (about 10 GB). Better wording and judgement.",
            "large": "A large model fits (20 GB or more). Best results, also on long documents.", None: "The app could not read how much memory this computer has."}[tier]
    return {"memoryGb": None if mem is None else round(mem), "graphics": gpu, "roomGb": None if room is None else round(room), "tier": tier, "advice": said,
            "slow": gpu is None, "inDocker": os.path.exists("/.dockerenv")}


# ---------------------------------------------------------------- talking to the service

def _http(url: str, body: dict | None = None, key: str = "", timeout: int = TIMEOUT_S):
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {key}"} if key else {})}, method="GET" if body is None else "POST")
    return urllib.request.urlopen(req, timeout=timeout)      # noqa: S310  (the address is the user's own setting)


def _where(s: dict) -> str:
    return (s["url"] or LOCAL_URL).rstrip("/") if s["mode"] == "local" else s["url"].rstrip("/")


def _explain(err: Exception, s: dict) -> ApiError:
    where = _where(s)
    if isinstance(err, urllib.error.HTTPError):
        try:
            said = json.loads(err.read().decode("utf-8", "replace"))
            said = said.get("error", said) if isinstance(said, dict) else said
            said = said.get("message", said) if isinstance(said, dict) else said
        except Exception:
            said = err.reason
        if err.code in (401, 403):
            return ApiError(502, "llm", "The model service refused the key.")
        if err.code == 404:
            return ApiError(502, "llm", f"The model service does not know the model {s['model'] or '(none chosen)'}: {str(said)[:200]}")
        return ApiError(502, "llm", f"The model service answered with an error: {str(said)[:240]}")
    if isinstance(err, TimeoutError) or "timed out" in str(err).lower():
        return ApiError(504, "llm", "The model took too long to answer. A smaller model, or a computer with a graphics card, is faster.")
    hint = " In Docker, switch on the model service of the app (see the guide), or give the address of one that runs elsewhere." if os.path.exists("/.dockerenv") else \
        " Start it, or install it first (the usual one is Ollama)." if s["mode"] == "local" else ""
    return ApiError(502, "llm_down", f"No model service answers at {where}.{hint}")


def models() -> list[dict]:
    """The models the service has, largest first, each with whether it fits this computer."""
    s = settings()
    if s["mode"] == "off":
        return []
    room = computer()["roomGb"]
    try:
        if s["mode"] == "local":
            with _http(_where(s) + "/api/tags", timeout=8) as r:
                data = json.load(r)
            out = []
            for m in data.get("models") or []:
                d = m.get("details") or {}
                if d.get("family") in _NOT_CHAT or any(f in _NOT_CHAT for f in d.get("families") or []):
                    continue
                gb = (m.get("size") or 0) / 2**30
                out.append({"name": m["name"], "sizeGb": round(gb, 1), "parameters": d.get("parameter_size") or "", "fits": room is None or gb * 1.2 <= room})
            return sorted(out, key=lambda m: -m["sizeGb"])
        with _http(_where(s) + "/models", key=s["key"], timeout=8) as r:
            data = json.load(r)
        return [{"name": m.get("id"), "sizeGb": None, "parameters": "", "fits": True} for m in data.get("data") or [] if m.get("id")]
    except Exception as err:
        raise _explain(err, s) from err


def embed(texts: list[str]) -> list[list[float]] | None:
    """Each text as a row of numbers, so that texts with a like meaning can be told by how close their rows are.
    Uses a small embedding model of the local service when it has one. None when there is none: callers fall back
    to comparing words."""
    s = settings()
    if s["mode"] != "local" or not texts:
        return None
    try:
        with _http(_where(s) + "/api/tags", timeout=8) as r:
            tags = json.load(r).get("models") or []
        model = next((m["name"] for m in tags if (m.get("details") or {}).get("family") in _NOT_CHAT), None)
        if not model:
            return None
        with _http(_where(s) + "/api/embed", {"model": model, "input": [t[:1000] for t in texts]}, timeout=120) as r:
            rows = json.load(r).get("embeddings")
        return rows if isinstance(rows, list) and len(rows) == len(texts) else None
    except Exception:                                # the comparison still works without it
        return None


def chat(system: str, user: str, *, max_tokens: int = 1200) -> dict:
    """One question, answered as a JSON object. Raises when the assistant is off, not reachable, or answers nonsense."""
    s = settings()
    if s["mode"] == "off":
        raise ApiError(409, "llm_off", "The assistant is switched off. Switch it on under Assistant.")
    if not s["model"]:
        raise ApiError(409, "llm_off", "Choose a model under Assistant first.")
    note = context()
    if note:
        system += "\n\nAbout the organisation these words come from (use it, do not repeat it):\n" + note
    try:
        if s["mode"] == "local":
            body = {"model": s["model"], "stream": False, "format": "json", "options": {"temperature": 0.1, "num_ctx": 8192, "num_predict": max_tokens},
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
            with _http(_where(s) + "/api/chat", body) as r:
                text = (json.load(r).get("message") or {}).get("content") or ""
        else:
            body = {"model": s["model"], "temperature": 0.1, "max_tokens": max_tokens, "response_format": {"type": "json_object"},
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
            with _http(_where(s) + "/chat/completions", body, s["key"]) as r:
                text = ((json.load(r).get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    except ApiError:
        raise
    except Exception as err:
        raise _explain(err, s) from err
    return parse_json(text)


def parse_json(text: str) -> dict:
    """The object in a model's answer, also when it is wrapped in words or a code fence."""
    text = text.strip()
    for candidate in (text, re.sub(r"^```(?:json)?\s*|\s*```$", "", text), (re.search(r"\{.*\}", text, re.S) or [None])[0] if "{" in text else None):
        if not candidate:
            continue
        try:
            got = json.loads(candidate)
            if isinstance(got, dict):
                return got
            if isinstance(got, list):
                return {"items": got}
        except ValueError:
            continue
    raise ApiError(502, "llm_answer", "The model did not answer in the form the app asked for. Try again, or use a larger model.")


def test() -> dict:
    got = chat("You answer with JSON only.", 'Answer exactly {"ok": true}', max_tokens=20)
    return {"ok": bool(got), "model": settings()["model"]}


# ---------------------------------------------------------------- getting a model (local service only)

def pull(model: str) -> dict:
    s = settings()
    model = model.strip()
    if s["mode"] != "local":
        raise ApiError(409, "bad_request", "Models are downloaded by the local model service only.")
    if not re.fullmatch(r"[\w.\-/]+(:[\w.\-]+)?", model):
        raise ApiError(422, "bad_request", "That is not the name of a model, for example llama3.1:8b")
    if _pull["running"]:
        raise ApiError(409, "running", f"{_pull['model']} is being downloaded.")
    _pull.update({"model": model, "status": "starting", "done": 0, "total": 0, "error": None, "running": True})

    def work():
        try:
            with _http(_where(s) + "/api/pull", {"model": model, "stream": True}, timeout=3600) as r:
                for line in r:
                    try:
                        ev = json.loads(line)
                    except ValueError:
                        continue
                    if ev.get("error"):
                        _pull["error"] = str(ev["error"])[:300]
                        break
                    _pull.update({"status": ev.get("status") or _pull["status"], "done": ev.get("completed") or _pull["done"], "total": ev.get("total") or _pull["total"]})
        except Exception as err:
            _pull["error"] = _explain(err, s).detail
        finally:
            _pull["running"] = False
    threading.Thread(target=work, daemon=True, name="ontodesk-pull").start()
    return dict(_pull)


def state() -> dict:
    s = public()
    out = {"settings": s, "computer": computer(), "context": context(), "pull": dict(_pull), "models": [], "reachable": None, "error": None, "localUrl": LOCAL_URL}
    if s["mode"] != "off":
        try:
            out["models"] = models()
            out["reachable"] = True
        except ApiError as err:
            out["reachable"], out["error"] = False, err.detail
    return out
