"""Trying a model out before relying on it: does it answer, how fast, in the form the app asks for."""

import time

from ontodesk.core import assistant
from ontodesk.core.store import ApiError

GOOD = {"terms": [{"n": 1, "keep": True, "definition": "A charge for a late return."}, {"n": 2, "keep": False, "definition": ""}, {"n": 3, "keep": True, "definition": "A shelf for reserved volumes."}]}


def on(monkeypatch, answer):
    monkeypatch.setattr(assistant, "settings", lambda: {"mode": "gateway", "url": "http://x", "model": "reading-room-large", "key": "", "auth": "bearer", "keyFrom": None})
    asked = []

    def chat(system, user, *, max_tokens=1200, model=None, timeout=600):
        asked.append((model, timeout))
        got = answer(model)
        if isinstance(got, Exception):
            raise got
        return got
    monkeypatch.setattr(assistant, "chat", chat)
    return asked


def test_which_models_are_worth_trying():
    ok = assistant.worth_trying
    assert ok("mistralai/mistral-large") and ok("google/gemma-3-12b-it") and ok("meta/llama-3.3-70b-instruct") and ok("some/model-3.5-bolt-e4b")
    for other in ("nvidia/embed-qa-4", "nvidia/llama-3.1-nemoguard-8b-topic-control", "some/model-safety-guard-8b", "some/model-3.5-super-vl-120b", "some/model-nano-omni-30b",
                  "bigcode/starcoder2-15b", "nvidia/ai-synthetic-video-detector", "fastino/gliner2-pii", "baai/bge-m3", "nvidia/nv-rerankqa-mistral-4b", "openai/whisper-large"):
        assert not ok(other), other


def test_a_model_that_answers_well_one_that_answers_badly_and_ones_that_do_not(monkeypatch):
    asked = on(monkeypatch, lambda m: GOOD)
    got = assistant.check()
    assert got["ok"] and got["sound"] and got["model"] == "reading-room-large" and got["verdict"].startswith("answers well") and asked[0][1] == 60
    on(monkeypatch, lambda m: {"terms": [{"n": 1, "keep": False}, {"n": 2, "keep": True}, {"n": 3, "keep": True}]})
    got = assistant.check("branch-small")
    assert got["ok"] and not got["sound"] and "wrongly" in got["verdict"] and got["model"] == "branch-small"
    on(monkeypatch, lambda m: {"answer": "Here are the terms"})
    assert assistant.check()["verdict"] == "not in the form asked for"
    on(monkeypatch, lambda m: ApiError(502, "llm_busy", "The limit of this key is reached."))
    assert assistant.check()["verdict"] == "too many requests"
    on(monkeypatch, lambda m: ApiError(504, "llm", "The model took too long to answer."))
    got = assistant.check()
    assert not got["ok"] and got["verdict"] == "no answer in time" and "too long" in got["detail"]


def test_the_models_of_a_service_are_tried_and_the_ones_that_answer_come_first(monkeypatch):
    on(monkeypatch, lambda m: GOOD if m in ("reading-room-large", "branch-small") else {"terms": []} if m == "odd-one" else ApiError(504, "llm", "The model took too long to answer."))
    monkeypatch.setattr(assistant, "models", lambda: [{"name": n} for n in ("stacks-embed-1", "odd-one", "slow-one", "branch-small", "reading-room-large", "desk-guard-2")])
    assistant.survey()
    for _ in range(100):
        if not assistant.survey_state()["running"]:
            break
        time.sleep(0.02)
    st = assistant.survey_state()
    names = [r["model"] for r in st["rows"]]
    assert st["total"] == 4 and set(names) == {"reading-room-large", "branch-small", "odd-one", "slow-one"}      # the ones for other jobs are not tried
    assert set(names[:2]) == {"reading-room-large", "branch-small"} and all(r["ok"] for r in st["rows"][:2]) and not any(r["ok"] for r in st["rows"][2:])
