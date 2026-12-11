"""The assistant: a language model the app can ask, on the user's own computer or at a service they choose.

It is off until switched on. Nothing the model says is applied by itself: what it proposes goes to a screen
where the user accepts, changes or rejects it. Every task is sized so that a small model can do it: one short
question at a time, with an answer in a fixed form that the app checks.

The services understood: Ollama (the usual way to run a model locally), Anthropic, OpenAI and Google with the
user's own key, and a gateway: any address that speaks the OpenAI chat format. The app ships no model. With an
outside service, the text the app asks about leaves this computer; the screens say so."""

from __future__ import annotations

import ctypes
import json
import os
import time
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

MODES = ("off", "local", "anthropic", "openai", "gemini", "gateway")
EXTERNAL = ("anthropic", "openai", "gemini", "gateway")          # text goes to a service outside this computer
BASE = {"anthropic": "https://api.anthropic.com/v1", "openai": "https://api.openai.com/v1", "gemini": "https://generativelanguage.googleapis.com/v1beta"}
NAMES = {"local": "the model service", "anthropic": "Anthropic", "openai": "OpenAI", "gemini": "Google", "gateway": "the gateway"}
AUTHS = ("bearer", "api-key")                        # how a gateway wants its key: Authorization: Bearer …, or api-key: …
LOCAL_URL = os.environ.get("ONTODESK_LLM_URL") or "http://localhost:11434"
ENV_KEY = "ONTODESK_LLM_KEY"                         # a key given to the app from outside (Docker), used when none is saved
TIMEOUT_S = 600
_NOT_CHAT = ("bert", "nomic-bert", "clip")           # families of models that turn text into numbers, not into answers
_NOT_CHAT_NAMES = ("embed", "whisper", "tts", "dall-e", "moderation", "image", "audio", "realtime", "transcribe", "davinci", "babbage", "sora")
_pull = {"model": None, "status": "", "done": 0, "total": 0, "error": None, "running": False}


# ---------------------------------------------------------------- settings

def _path():
    return store.DRAFTS.dir.parent / "assistant.json"


def _mode(value) -> str | None:
    value = "gateway" if value == "other" else value         # the earlier name of the gateway
    return value if value in MODES else None


def _stored() -> dict:
    """The file: the service in use, and per service what was entered for it, so that changing the service
    never hands one service's key or model to another."""
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    mode = _mode(data.get("mode")) or "off"
    by = data.get("by") if isinstance(data.get("by"), dict) else {}
    if "by" not in data and mode != "off":           # a file of an earlier version: one flat set
        by = {mode: {k: data.get(k) or "" for k in ("url", "model", "key")}}
    return {"mode": mode, "by": {m: dict(v) for m, v in by.items() if m in MODES and isinstance(v, dict)}}


def settings() -> dict:
    data = _stored()
    mode = data["mode"]
    mine = data["by"].get(mode, {})
    key = str(mine.get("key") or "")
    key_from = "setting" if key else None
    if not key and mode in EXTERNAL and os.environ.get(ENV_KEY):
        key, key_from = os.environ[ENV_KEY], "environment"
    return {"mode": mode, "url": str(mine.get("url") or "").strip(), "model": str(mine.get("model") or "").strip(), "key": key,
            "auth": mine.get("auth") if mine.get("auth") in AUTHS else "bearer", "keyFrom": key_from}


def public() -> dict:
    s = settings()
    return {"mode": s["mode"], "url": s["url"] or (LOCAL_URL if s["mode"] == "local" else ""), "model": s["model"], "hasKey": bool(s["key"]),
            "keyFrom": s["keyFrom"], "auth": s["auth"], "external": s["mode"] in EXTERNAL}


def save(new: dict) -> dict:
    data = _stored()
    mode = _mode(new.get("mode")) or data["mode"]
    mine = dict(data["by"].get(mode, {}))
    for k in ("url", "model"):
        if new.get(k) is not None:
            mine[k] = str(new[k]).strip().rstrip("/") if k == "url" else str(new[k]).strip()
    if new.get("auth") in AUTHS:
        mine["auth"] = new["auth"]
    if new.get("forgetKey"):
        mine["key"] = ""
    elif new.get("key"):
        mine["key"] = str(new["key"]).strip()
    if mode in ("local", "gateway") and mine.get("url") and not re.match(r"^https?://", mine["url"], re.I):
        raise ApiError(422, "bad_request", "The address must start with http:// or https://")
    if mode in BASE:
        mine.pop("url", None)                        # these services have one address, which the app knows
    data["mode"] = mode
    if mode != "off":
        data["by"][mode] = mine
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

def _http(url: str, body: dict | None = None, headers: dict | None = None, timeout: int = TIMEOUT_S):
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json", **(headers or {})}, method="GET" if body is None else "POST")
    return urllib.request.urlopen(req, timeout=timeout)      # noqa: S310  (the address is the user's own setting, or the fixed one of a service)


def _json(url: str, body: dict | None = None, headers: dict | None = None, timeout: int = TIMEOUT_S) -> dict:
    with _http(url, body, headers, timeout) as r:
        got = json.load(r)
    return got if isinstance(got, dict) else {}


def _where(s: dict) -> str:
    if s["mode"] == "local":
        return (s["url"] or LOCAL_URL).rstrip("/")
    return BASE.get(s["mode"], s["url"]).rstrip("/")


def _headers(s: dict) -> dict:
    key = s["key"]
    if s["mode"] == "anthropic":
        return {"x-api-key": key, "anthropic-version": "2023-06-01"}
    if s["mode"] == "gemini":
        return {"x-goog-api-key": key}
    if s["mode"] == "gateway" and s["auth"] == "api-key":
        return {"api-key": key} if key else {}
    return {"Authorization": f"Bearer {key}"} if key and s["mode"] != "local" else {}


def _needs(s: dict) -> None:
    """What must be entered before the service can be asked at all."""
    if s["mode"] in BASE and not s["key"]:
        raise ApiError(409, "llm_setup", f"Enter your key for {NAMES[s['mode']]}.")
    if s["mode"] == "gateway" and not s["url"]:
        raise ApiError(409, "llm_setup", "Enter the address of the gateway, then Save.")


def _explain(err: Exception, s: dict) -> ApiError:
    where, who = _where(s), NAMES.get(s["mode"], "the model service")
    who = who[:1].upper() + who[1:]
    if isinstance(err, urllib.error.HTTPError):
        try:
            said = json.loads(err.read().decode("utf-8", "replace"))
            said = said[0] if isinstance(said, list) and said else said
            said = said.get("error", said) if isinstance(said, dict) else said
            said = said.get("message", said) if isinstance(said, dict) else said
        except Exception:
            said = err.reason
        if err.code in (401, 403):
            return ApiError(502, "llm", f"{who} refused the key." if s["key"] else f"{who} wants a key.")
        if err.code == 404:
            return ApiError(502, "llm", f"{who} does not know the model {s['model'] or '(none chosen)'}: {str(said)[:200]}")
        if err.code == 429:
            return ApiError(502, "llm_busy", f"{who} says the limit of this key is reached. Wait, or check the plan of the key: {str(said)[:160]}")
        return ApiError(502, "llm", f"{who} answered with an error: {str(said)[:240]}")
    if isinstance(err, TimeoutError) or "timed out" in str(err).lower():
        return ApiError(504, "llm_slow", "The model took too long to answer." + (" A smaller model, or a computer with a graphics card, is faster." if s["mode"] == "local" else ""))
    if s["mode"] != "local":
        return ApiError(502, "llm_down", f"{who} cannot be reached at {where}. Check the address and the internet connection.")
    hint = " In Docker, switch on the model service of the app (see the guide), or give the address of one that runs elsewhere." if os.path.exists("/.dockerenv") else \
        " Start it, or install it first (the usual one is Ollama)."
    return ApiError(502, "llm_down", f"No model service answers at {where}.{hint}")


def _names_anywhere(obj, want: str = "chat/completions") -> list[str]:
    """Model names in an answer of a form the app does not know. Some gateways answer with a catalogue of their own:
    groups, each with a list of models and the path it is served at. Where groups name a path, only those of the
    chat format count."""
    groups: list[tuple[list, str]] = []

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k.lower() in ("models", "data") and isinstance(v, list):
                    groups.append((v, " ".join(str(x) for x in o.values() if isinstance(x, str)).lower()))
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(obj)
    if any(want in said for _, said in groups):
        groups = [g for g in groups if want in g[1]]
    names = []
    for rows, _ in groups:
        for m in rows:
            name = m if isinstance(m, str) else (m.get("id") or m.get("name") or m.get("model")) if isinstance(m, dict) else None
            if isinstance(name, str) and 0 < len(name) <= 120 and name not in names:
                names.append(name)
    return names


def _listed(s: dict) -> list[dict]:
    """What an outside service says it has, as it says it."""
    if s["mode"] == "gemini":
        return _json(_where(s) + "/models?pageSize=1000", headers=_headers(s), timeout=15).get("models") or []
    got = _json(_where(s) + ("/models?limit=1000" if s["mode"] == "anthropic" else "/models"), headers=_headers(s), timeout=15)
    if isinstance(got.get("data"), list):
        return got["data"]
    return [{"id": n} for n in _names_anywhere(got)] if s["mode"] == "gateway" else []


def models() -> list[dict]:
    """The models the service has, each with whether it fits this computer (a local one) and what it is called."""
    s = settings()
    if s["mode"] == "off":
        return []
    _needs(s)
    try:
        if s["mode"] == "local":
            room = computer()["roomGb"]
            data = _json(_where(s) + "/api/tags", timeout=8)
            out = []
            for m in data.get("models") or []:
                d = m.get("details") or {}
                if d.get("family") in _NOT_CHAT or any(f in _NOT_CHAT for f in d.get("families") or []):
                    continue
                gb = (m.get("size") or 0) / 2**30
                out.append({"name": m["name"], "sizeGb": round(gb, 1), "parameters": d.get("parameter_size") or "", "fits": room is None or gb * 1.2 <= room})
            return sorted(out, key=lambda m: -m["sizeGb"])
        rows = [m for m in _listed(s) if isinstance(m, dict)]
        if s["mode"] == "gemini":
            names = [(str(m.get("name") or "").removeprefix("models/"), m.get("displayName") or "") for m in rows if "generateContent" in (m.get("supportedGenerationMethods") or [])]
        else:
            names = [(str(m.get("id") or ""), m.get("display_name") or "") for m in rows]
            if s["mode"] == "openai":
                names = [n for n in names if not any(w in n[0].lower() for w in _NOT_CHAT_NAMES)]
        return [{"name": n, "title": title, "sizeGb": None, "parameters": "", "fits": True} for n, title in sorted(set(names)) if n]
    except ApiError:
        raise
    except Exception as err:
        raise _explain(err, s) from err


def _embed_model(s: dict) -> str | None:
    rows = [m for m in _listed(s) if isinstance(m, dict)]
    if s["mode"] == "gemini":
        names = [str(m.get("name") or "") for m in rows if any(k in (m.get("supportedGenerationMethods") or []) for k in ("embedContent", "batchEmbedContents"))]
    else:
        names = [str(m.get("id") or "") for m in rows if "embed" in str(m.get("id") or "").lower()]
    return min(names, key=lambda n: ("small" not in n, "embedding" not in n, len(n)), default=None)


def embed(texts: list[str]) -> list[list[float]] | None:
    """Each text as a row of numbers, so that texts with a like meaning can be told by how close their rows are.
    Uses an embedding model of the service when it has one. None when there is none: callers fall back to
    comparing words."""
    s = settings()
    if s["mode"] in ("off", "anthropic") or not texts:       # Anthropic has no embedding models
        return None
    texts = [t[:1000] for t in texts]
    try:
        _needs(s)
        if s["mode"] == "local":
            tags = _json(_where(s) + "/api/tags", timeout=8).get("models") or []
            model = next((m["name"] for m in tags if (m.get("details") or {}).get("family") in _NOT_CHAT), None)
            if not model:
                return None
            rows = _json(_where(s) + "/api/embed", {"model": model, "input": texts}, timeout=120).get("embeddings")
        else:
            model = _embed_model(s)
            if not model:
                return None
            rows = []
            for i in range(0, len(texts), 96):
                part = texts[i:i + 96]
                if s["mode"] == "gemini":
                    got = _json(f"{_where(s)}/{model}:batchEmbedContents", {"requests": [{"model": model, "content": {"parts": [{"text": t}]}} for t in part]}, _headers(s), 120)
                    rows += [e.get("values") for e in got.get("embeddings") or []]
                else:
                    got = _json(_where(s) + "/embeddings", {"model": model, "input": part}, _headers(s), 120)
                    rows += [e.get("embedding") for e in sorted(got.get("data") or [], key=lambda e: e.get("index", 0))]
        return rows if isinstance(rows, list) and len(rows) == len(texts) and all(isinstance(r, list) and r for r in rows) else None
    except Exception:                                # the comparison still works without it
        return None


def _try(url: str, bodies: list[dict], headers: dict, timeout: int = TIMEOUT_S) -> dict:
    """Ask with the first body; where the service says the request itself is wrong (a setting this model does not take), ask with the next."""
    for n, body in enumerate(bodies):
        try:
            return _json(url, body, headers, timeout)
        except urllib.error.HTTPError as err:
            if err.code != 400 or n == len(bodies) - 1:
                raise
    return {}


def chat(system: str, user: str, *, max_tokens: int = 1200, model: str | None = None, timeout: int = TIMEOUT_S) -> dict:
    """One question, answered as a JSON object. Raises when the assistant is off, not reachable, or answers nonsense.
    `model` asks another model than the chosen one (to try it out); `timeout` is how long the answer may take."""
    s = settings()
    if model:
        s = {**s, "model": model}
    if s["mode"] == "off":
        raise ApiError(409, "llm_off", "The assistant is switched off. Switch it on under Assistant.")
    _needs(s)
    if not s["model"]:
        raise ApiError(409, "llm_off", "Choose a model under Assistant first.")
    note = context()
    if note:
        system += "\n\nAbout the organisation these words come from (use it, do not repeat it):\n" + note
    where, head, model = _where(s), _headers(s), s["model"]
    try:
        if s["mode"] == "local":
            body = {"model": model, "stream": False, "format": "json", "options": {"temperature": 0.1, "num_ctx": 8192, "num_predict": max_tokens},
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
            text = (_json(where + "/api/chat", body, timeout=timeout).get("message") or {}).get("content") or ""
        elif s["mode"] == "anthropic":
            got = _json(where + "/messages", {"model": model, "max_tokens": max(max_tokens, 1024), "system": system, "messages": [{"role": "user", "content": user}]}, head, timeout)
            if got.get("stop_reason") == "refusal":
                raise ApiError(502, "llm_answer", "The model declined to answer this.")
            text = "".join(b.get("text") or "" for b in got.get("content") or [] if isinstance(b, dict) and b.get("type") == "text")
        elif s["mode"] == "gemini":
            body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": [{"text": user}]}],
                    "generationConfig": {"temperature": 0.1, "maxOutputTokens": max(max_tokens, 4096), "responseMimeType": "application/json"}}      # room for the model's own thinking
            got = _json(f"{where}/models/{model.removeprefix('models/')}:generateContent", body, head, timeout)
            parts = (((got.get("candidates") or [{}])[0].get("content") or {}).get("parts")) or []
            text = "".join(p.get("text") or "" for p in parts if isinstance(p, dict) and not p.get("thought"))
            if not text and (got.get("promptFeedback") or {}).get("blockReason"):
                raise ApiError(502, "llm_answer", "The service blocked this question.")
        else:
            msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
            form = {"type": "json_object"}
            roomy = max(max_tokens, 4096)                # newer models count their own thinking in this
            bodies = [{"model": model, "messages": msgs, "temperature": 0.1, "max_completion_tokens": roomy, "response_format": form},
                      {"model": model, "messages": msgs, "max_completion_tokens": roomy, "response_format": form},
                      {"model": model, "messages": msgs, "max_completion_tokens": roomy}] if s["mode"] == "openai" else \
                     [{"model": model, "messages": msgs, "temperature": 0.1, "max_tokens": roomy, "response_format": form},
                      {"model": model, "messages": msgs, "max_completion_tokens": roomy, "response_format": form},
                      {"model": model, "messages": msgs, "max_tokens": roomy}]
            got = _try(where + "/chat/completions", bodies, head, timeout)
            text = ((got.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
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


# ---------------------------------------------------------------- does a model do the job

# Names that say a model is for something else than answering questions about text: turning text into numbers,
# guarding, pictures, video, speech, code. Only used to choose which models are worth trying; any model can be tried by hand.
_OTHER_JOB = re.compile(r"embed|rerank|retriev|guard|safety|moderat|pii|detector|whisper|tts|speech|audio|transcri|image|vision|(?:^|[-_/.])(?:vl|vlm|omni|ocr|clip|video)(?:$|[-_/.])|cosmos|coder|starcoder|codestral|"
                        r"-code|sdxl|diffusion|flux|parakeet|canary|riva|(?:^|[-_/.])(?:bge|e5)(?:$|[-_/.])|colbert|ising|earth|protein|molecul|genom|weather|cuopt", re.I)
_CHECK_SYSTEM = "You judge phrases found in documents for a vocabulary. You answer with one JSON object and nothing else."
_CHECK_USER = ("Phrases found in a document, each with a sentence it stands in:\n"
               "1. Overdue fee :: An overdue fee is a charge for returning a volume late.\n"
               "2. Next page :: See the next page for the opening hours.\n"
               "3. Hold shelf :: Reserved volumes wait on the hold shelf.\n\n"
               "For each phrase say whether it is a term of the field (keep) and give a definition of at most 20 words, or an empty one.\n"
               'Answer as {"terms": [{"n": 1, "keep": true, "definition": "..."}, ...]} with one entry per phrase.')
_survey: dict = {"running": False, "stop": False, "rows": [], "total": 0}


def worth_trying(name: str) -> bool:
    return not _OTHER_JOB.search(name) and not any(w in name.lower() for w in _NOT_CHAT_NAMES)


def check(model: str | None = None, timeout: int = 60) -> dict:
    """Put one small question to a model, in the form the app uses for terms: does an answer come, how fast, and is it
    in the form asked for and sensible (the term kept, the page reference not)."""
    name = model or settings()["model"]
    start = time.time()
    try:
        got = chat(_CHECK_SYSTEM, _CHECK_USER, max_tokens=400, model=name, timeout=timeout)
    except ApiError as err:
        took = round(time.time() - start, 1)
        why = "too many requests" if err.code == "llm_busy" else "no answer in time" if err.status == 504 else "not in the form asked for" if err.code == "llm_answer" else "failed"
        return {"model": name, "ok": False, "seconds": took, "verdict": why, "detail": err.detail}
    took = round(time.time() - start, 1)
    rows = got.get("terms") if isinstance(got, dict) else None
    by = {r.get("n"): r for r in rows if isinstance(r, dict)} if isinstance(rows, list) else {}
    if len(by) < 3:
        return {"model": name, "ok": False, "seconds": took, "verdict": "not in the form asked for", "detail": "The answer did not list the three phrases."}
    right = bool(by.get(1, {}).get("keep")) and not by.get(2, {}).get("keep") and bool(str(by.get(1, {}).get("definition") or "").strip())
    return {"model": name, "ok": True, "seconds": took, "sound": right,
            "verdict": ("answers well" if right else "answers, but judged the example wrongly") + (", slowly" if took > 20 else ""), "detail": ""}


def survey_state() -> dict:
    return {"running": _survey["running"], "rows": list(_survey["rows"]), "total": _survey["total"]}


def survey(most: int = 14) -> dict:
    """Try the models of the service that could do the job, one after the other, in the background."""
    if _survey["running"]:
        return survey_state()
    names = [m["name"] for m in models() if worth_trying(m["name"])]
    chosen = settings()["model"]
    names = ([chosen] if chosen in names else []) + [n for n in names if n != chosen]
    names = names[:most]
    _survey.update({"running": True, "stop": False, "rows": [], "total": len(names)})

    def work() -> None:
        try:
            for n in names:
                if _survey["stop"]:
                    break
                _survey["rows"].append(check(n, timeout=45))
        finally:
            # the ones that answer well first, the fastest of them at the top
            _survey["rows"].sort(key=lambda r: (not r["ok"], not r.get("sound"), r["seconds"]))
            _survey["running"] = False
    threading.Thread(target=work, daemon=True, name="ontodesk-model-survey").start()
    return survey_state()


def survey_stop() -> dict:
    _survey["stop"] = True
    return survey_state()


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
    by = _stored()["by"]
    # what is entered for each service, so the screen can show which are set up; never a key
    saved = {m: {"model": str(by.get(m, {}).get("model") or ""), "hasKey": bool(by.get(m, {}).get("key")) or (m in EXTERNAL and bool(os.environ.get(ENV_KEY))),
                 "url": str(by.get(m, {}).get("url") or "")} for m in MODES if m != "off"}
    out = {"settings": s, "computer": computer(), "context": context(), "pull": dict(_pull), "models": [], "reachable": None, "error": None, "localUrl": LOCAL_URL,
           "services": {m: NAMES[m] for m in BASE}, "saved": saved}
    if s["mode"] != "off":
        try:
            out["models"] = models()
            out["reachable"] = True
        except ApiError as err:
            out["reachable"], out["error"] = False, err.detail
    return out
