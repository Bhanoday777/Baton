"""Ops copilot: off by default, validated read-only tools, and no answer without real citations.

No real model is called: a scripted fake stands in, so these test OUR guarantees, not the model's quality.
"""
import json

import httpx
import pytest

from app.copilot import llm as llm_mod
from app.copilot import tools
from app.copilot.agent import ask
from app.copilot.llm import GeminiLLM, LLMError, OllamaLLM, Reply, ToolCall
from tests.db_fixtures import wait_for

WINDOW = {"start": "17:00", "end": "17:30"}


class FakeLLM:
    """Plays back a script. Each step is a Reply, or a function of the messages that returns one."""
    name, model = "fake", "scripted"

    def __init__(self, *script):
        self.script = list(script)
        self.seen: list[list[dict]] = []

    def chat(self, messages, tool_specs):
        self.seen.append([dict(m) for m in messages])
        step = self.script.pop(0) if len(self.script) > 1 else self.script[0]
        return step(messages) if callable(step) else step


def call(name, **args):
    return Reply(text="", tool_calls=[ToolCall(name, args)])


def say(text):
    return Reply(text=text, tool_calls=[])


def tool_rows(messages):
    """Every row the tools have returned to the model so far."""
    return [r for m in messages if m["role"] == "tool" for r in json.loads(m["content"]).get("rows", [])]


def cite_first_row(messages):
    return say(f"Orders queued up around then [{tool_rows(messages)[0]['id']}].")


@pytest.fixture
def run_id(api):
    rid = api.post("/api/runs", json={"scenario": "mini", "strategy": "greedy", "seed": 7}).json()["run_id"]
    assert wait_for(api, rid)["status"] == "done"
    return rid


def use(monkeypatch, fake):
    monkeypatch.setattr(llm_mod, "get_llm", lambda: fake)


# ---------------------------------------------------------------- off by default
def test_switched_off_unless_configured(api, run_id, monkeypatch):
    monkeypatch.delenv("BATON_COPILOT", raising=False)
    assert api.get("/api/copilot").json()["enabled"] is False
    r = api.post(f"/api/runs/{run_id}/ask", json={"question": "why?"})
    assert r.status_code == 503 and "BATON_COPILOT" in r.json()["detail"]


def test_gemini_without_a_key_counts_as_off(api, monkeypatch):
    monkeypatch.setenv("BATON_COPILOT", "gemini")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    body = api.get("/api/copilot").json()
    assert body["enabled"] is False and "GEMINI_API_KEY" in body["detail"]


# ---------------------------------------------------------------- tools
def test_metric_rows_have_ids_and_per_interval_numbers(api, run_id):
    rows = tools.run_tool(run_id, "get_metrics", {**WINDOW, "every_minutes": 10}, ids=tools.Ids())
    assert [r["time"] for r in rows] == ["17:00", "17:10", "17:20", "17:30"]
    assert all(r["id"].startswith("M") for r in rows)
    assert "on_time_pct_this_interval" in rows[-1] and "queued" in rows[-1]


def test_event_rows_are_filtered_by_time_and_type(api, run_id):
    rows = tools.run_tool(run_id, "get_events", {**WINDOW, "type": "ORDER_ASSIGNED", "limit": 5}, ids=tools.Ids())
    assert 0 < len(rows) <= 5
    assert all(r["type"] == "ORDER_ASSIGNED" and "17:00" <= r["time"][:5] <= "17:30" and r["id"].startswith("E")
               for r in rows)


def test_event_counts(api, run_id):
    rows = tools.run_tool(run_id, "count_events", WINDOW, ids=tools.Ids())
    counts = {r["type"]: r["count"] for r in rows}
    assert counts["ORDER_CREATED"] > 0 and all(r["id"].startswith("C") for r in rows)


def test_tools_only_see_their_own_run(api, run_id):
    assert tools.run_tool(run_id + 999, "get_events", WINDOW, ids=tools.Ids()) == []


@pytest.mark.parametrize("name, args", [
    ("drop_table", {}),
    ("get_events", {"start": "25:00", "end": "26:00"}),
    ("get_events", {"start": "18:00", "end": "17:00"}),
    ("get_events", {**WINDOW, "limit": 100000}),
    ("get_events", {**WINDOW, "type": "x'; DROP TABLE events; --"}),
    ("get_events", {**WINDOW, "run_id": 1}),               # the model cannot choose which run it reads
    ("get_metrics", {"start": "17:00"}),
])
def test_bad_tool_calls_are_rejected(api, run_id, name, args):
    with pytest.raises(tools.ToolError):
        tools.run_tool(run_id, name, args, ids=tools.Ids())


# ---------------------------------------------------------------- the citation guarantee
def test_answer_with_real_citations_is_returned_with_those_rows(api, run_id, monkeypatch):
    use(monkeypatch, FakeLLM(call("get_metrics", **WINDOW), cite_first_row))
    body = api.post(f"/api/runs/{run_id}/ask", json={"question": "why did on-time drop?"}).json()
    assert body["answered"] is True
    [cited] = body["citations"]
    assert f"[{cited['id']}]" in body["answer"] and cited["time"] == "17:00"
    assert body["tool_calls"] == [{"tool": "get_metrics", "args": WINDOW, "rows": 4, "error": None}]


@pytest.mark.parametrize("bad_answer", ["It was the traffic.", "Because of order 3 [E999999]."])
def test_uncited_or_invented_citations_are_never_shown(api, run_id, monkeypatch, bad_answer):
    fake = FakeLLM(call("get_metrics", **WINDOW), say(bad_answer))
    use(monkeypatch, fake)
    body = api.post(f"/api/runs/{run_id}/ask", json={"question": "why?"}).json()
    assert body["answered"] is False and body["answer"] is None and body["message"]
    assert len(fake.seen) == 3, "one chance to correct itself, then refused"


def test_the_model_can_correct_itself(api, run_id, monkeypatch):
    use(monkeypatch, FakeLLM(call("get_metrics", **WINDOW), say("Traffic."), cite_first_row))
    assert api.post(f"/api/runs/{run_id}/ask", json={"question": "why?"}).json()["answered"] is True


def test_a_bad_tool_call_is_reported_to_the_model_not_crashed(api, run_id):
    fake = FakeLLM(call("get_events", start="late"), call("get_metrics", **WINDOW), cite_first_row)
    result = ask(fake, run_id, "why?")
    assert result["answered"] is True
    assert result["tool_calls"][0]["error"]


def test_endless_tool_calls_stop(api, run_id):
    fake = FakeLLM(call("count_events", **WINDOW))
    result = ask(fake, run_id, "why?", max_steps=3)
    assert result["answered"] is False and len(fake.seen) == 3


def test_unreachable_model_is_a_clear_502(api, run_id, monkeypatch):
    def down(_):
        raise LLMError("cannot reach Ollama at http://localhost:11434")
    use(monkeypatch, FakeLLM(down))
    r = api.post(f"/api/runs/{run_id}/ask", json={"question": "why?"})
    assert r.status_code == 502 and "Ollama" in r.json()["detail"]


def test_unfinished_or_unknown_run(api, monkeypatch):
    use(monkeypatch, FakeLLM(say("x")))
    assert api.post("/api/runs/999/ask", json={"question": "why?"}).status_code == 404


# ---------------------------------------------------------------- provider adapters (no network)
def mock_http(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_ollama_adapter_reads_a_tool_call():
    def handler(request):
        body = json.loads(request.content)
        assert body["model"] == "m" and body["stream"] is False
        assert body["tools"][0]["function"]["name"] == "get_metrics"
        return httpx.Response(200, json={"message": {"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": "get_metrics", "arguments": WINDOW}}]}})

    reply = OllamaLLM("http://ollama", "m", mock_http(handler)).chat([{"role": "user", "content": "q"}], tools.SPECS)
    assert reply.tool_calls == [ToolCall("get_metrics", WINDOW)]


def test_gemini_adapter_sends_the_key_in_a_header_and_reads_text():
    def handler(request):
        assert request.headers["x-goog-api-key"] == "secret" and "secret" not in str(request.url)
        body = json.loads(request.content)
        assert body["systemInstruction"]["parts"][0]["text"] == "sys"
        assert body["contents"] == [{"role": "user", "parts": [{"text": "q"}]}]
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "done [M1]"}]}}]})

    reply = GeminiLLM("secret", "m", mock_http(handler)).chat(
        [{"role": "system", "content": "sys"}, {"role": "user", "content": "q"}], tools.SPECS)
    assert reply.text == "done [M1]" and reply.tool_calls == []


def test_provider_errors_do_not_leak_the_key():
    client = mock_http(lambda r: httpx.Response(429, text="quota"))
    with pytest.raises(LLMError) as e:
        GeminiLLM("secret", "m", client).chat([{"role": "user", "content": "q"}], tools.SPECS)
    assert "429" in str(e.value) and "secret" not in str(e.value)
