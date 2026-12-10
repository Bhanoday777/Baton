"""Question -> tool calls -> an answer that cites the rows it used, or no answer at all.

The guarantee is enforced here, not requested in a prompt: an answer is shown only if it cites at
least one row id AND every id it cites was really returned by a tool during this question.
What this does NOT guarantee is that the model reasoned correctly from those rows, which is why the
cited rows are returned to the user to check.
"""
from __future__ import annotations

import json
import re

from . import tools

MAX_STEPS = 8

SYSTEM = """You are an operations analyst for a delivery dispatch SIMULATION. Answer the question about ONE simulated run.
Rules:
- Use the tools to look things up. Do not guess and do not use outside knowledge.
- Start with get_metrics to find when numbers changed, then look at events around that time.
- Cite the id of every row you rely on in square brackets, like [M42] or [E1305] or [C2]. Only cite ids the tools returned.
- Answer in at most 5 short sentences. If the data does not explain it, say so, still citing the rows you checked.
- Traffic is simulated (it rises by the hour of day); there is no real-world cause to invent."""

_BRACKET = re.compile(r"\[([^\[\]]*)\]")
_ID = re.compile(r"\b[MEC]\d+\b")


def cited_ids(text: str) -> list[str]:
    """Row ids written in square brackets, in order, without repeats. Accepts [M1, E2]."""
    found = [i for group in _BRACKET.findall(text) for i in _ID.findall(group)]
    return list(dict.fromkeys(found))


def ask(llm, run_id: int, question: str, context: str = "", max_steps: int = MAX_STEPS) -> dict:
    messages: list[dict] = [{"role": "system", "content": SYSTEM},
                            {"role": "user", "content": f"{context}\n\nQuestion: {question}".strip()}]
    retrieved: dict[str, dict] = {}
    log: list[dict] = []
    ids = tools.Ids()
    corrected = False

    def result(answer=None, citations=(), message=None):
        return {"answered": answer is not None, "answer": answer, "citations": list(citations),
                "tool_calls": log, "message": message}

    for _ in range(max_steps):
        reply = llm.chat(messages, tools.SPECS)
        messages.append({"role": "assistant", "content": reply.text, "tool_calls": reply.tool_calls,
                         "raw": reply.raw})
        if reply.tool_calls:
            for c in reply.tool_calls:
                try:
                    rows = tools.run_tool(run_id, c.name, c.args, ids)
                    payload, error = {"rows": rows}, None
                    retrieved.update({r["id"]: r for r in rows})
                except tools.ToolError as e:
                    rows, error = [], str(e)
                    payload = {"error": error}
                log.append({"tool": c.name, "args": c.args, "rows": len(rows), "error": error})
                messages.append({"role": "tool", "name": c.name, "content": json.dumps(payload, separators=(",", ":"))})
            continue

        cites = cited_ids(reply.text)
        unknown = [i for i in cites if i not in retrieved]
        if cites and not unknown:
            return result(reply.text.strip(), [retrieved[i] for i in cites])
        if corrected:
            break
        corrected = True
        problem = (f"You cited ids that no tool returned: {', '.join(unknown)}." if unknown
                   else "Your answer cites no rows.")
        messages.append({"role": "user", "content":
                         f"{problem} Use the tools if needed, then answer again, citing only ids the tools returned."})
    return result(message="The model did not give an answer backed by rows from this run, so nothing is shown. "
                          "Try asking about a specific time.")
