from fastapi import APIRouter

from app.schemas.runs import DisruptionInfo, ScenarioInfo, ScenarioList
from engine.dispatch import available
from engine.scenarios import list_scenarios, load_scenario

router = APIRouter()


@router.get("/scenarios", response_model=ScenarioList)
def scenarios() -> ScenarioList:
    """The scenario files on disk, plus the strategies that can run them."""
    out = []
    for name in list_scenarios():
        s = load_scenario(name)
        out.append(ScenarioInfo(
            name=name, description=s.description, start=s.start, end=s.end,
            riders=s.fleet.riders, capacity=s.fleet.capacity, speed_scale=s.traffic.speed_scale,
            disruptions=[DisruptionInfo(type=d.type, start=d.start, end=getattr(d, "end", None))
                         for d in s.disruptions]))
    return ScenarioList(scenarios=out, strategies=available())
