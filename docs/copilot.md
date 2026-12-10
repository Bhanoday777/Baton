# Ops copilot (optional)

Ask a question about a finished run, such as *"why did on-time drop at 7 pm?"*. The answer comes from a language model
and lists the database rows it relied on; click one to jump the map to that moment.

**It is off by default and nothing else depends on it.**

## Turn it on

In `.env`, pick one, then run `docker compose up -d api`.

**Ollama (local, nothing leaves your machine)**

1. Install [Ollama](https://ollama.com) and run `ollama pull qwen2.5:7b` (about 5 GB; any model with tool support works).
2. Set `BATON_COPILOT=ollama`.

If the API runs in Docker and cannot reach Ollama, set the environment variable `OLLAMA_HOST=0.0.0.0` for Ollama and
restart it. When running the API outside Docker, use `OLLAMA_URL=http://localhost:11434`.

**Gemini (free tier)**

Set `BATON_COPILOT=gemini` and `GEMINI_API_KEY=...` (from Google AI Studio). Your question and the retrieved rows,
which are all simulated data, are sent to Google. Keep the key in `.env`, which is not committed.

## What the model can do

Only these, only for the run on screen, only reading:

| Tool | Returns | Row ids |
|---|---|---|
| `get_metrics(start, end, every_minutes)` | on-time %, queue, at-risk, riders over time, plus per-interval figures | `M…` |
| `count_events(start, end)` | number of events by type | `C…` |
| `get_events(start, end, type, limit)` | individual events | `E…` |

Arguments are validated (times, a fixed list of event types, row limits, no extra fields). The model never writes SQL
and cannot choose another run. Only the `events` and `metric_snapshots` tables are read.

## The citation rule

An answer is shown only if it cites at least one row **and** every id it cites was returned by a tool while answering
that question. Otherwise the model gets one chance to fix it, and after that nothing is shown.

This proves the cited rows exist. It does **not** prove the explanation is right: a model can read real rows and draw a
wrong conclusion from them. That is why the rows are displayed.

## Testing

`tests/test_copilot.py` uses a scripted stand-in for the model to test the tools, the validation, the citation rule and
the request format of both providers. It does not measure how good any real model's answers are.
