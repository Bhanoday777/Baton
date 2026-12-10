"""Optional ops copilot. Everything else in the API works with this switched off."""
from fastapi import APIRouter, HTTPException

from app.api.runs import _run_or_404
from app.copilot import llm as llm_mod
from app.copilot.agent import ask
from app.schemas.copilot import Answer, CopilotStatus, Question

router = APIRouter()


@router.get("/copilot", response_model=CopilotStatus)
def copilot_status() -> CopilotStatus:
    return CopilotStatus(**llm_mod.status())


@router.post("/runs/{run_id}/ask", response_model=Answer)
def ask_about_run(run_id: int, q: Question) -> Answer:
    """Ask about one finished run. The model may only read that run's events and metrics."""
    llm = llm_mod.get_llm()
    if llm is None:
        raise HTTPException(503, f"ops copilot is off: {llm_mod.status()['detail']} (BATON_COPILOT)")
    run = _run_or_404(run_id)
    if run["status"] != "done":
        raise HTTPException(409, f"run {run_id} is {run['status']}; ask once it has finished")
    window = run["summary"]["sim_window"]
    hhmm = lambda t: f"{int(t) // 3600 % 24:02d}:{int(t) // 60 % 60:02d}"
    context = (f"Run: scenario {run['scenario']}, strategy {run['strategy']}, simulated time "
               f"{hhmm(window['start'])} to {hhmm(window['last_event'])}. "
               f"Whole-run on-time: {run['summary']['on_time_pct']}%.")
    try:
        return Answer(**ask(llm, run_id, q.question, context))
    except llm_mod.LLMError as e:
        raise HTTPException(502, str(e)) from None
