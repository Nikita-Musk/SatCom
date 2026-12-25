from pydantic import ValidationError
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response

from app.api.dependencies import get_scenario_repository
from app.domain.scenario import Scenario, ScenarioNameTaken, ScenarioRepository
from app.schemas.budget import BudgetRequest
from app.schemas.scenario import ScenarioIn, ScenarioOut, ScenarioSummary

router = APIRouter(tags=["scenarios"])


def _summary(scenario: Scenario) -> ScenarioSummary:
    assert scenario.id is not None and scenario.updated_at is not None
    return ScenarioSummary(
        id=scenario.id,
        name=scenario.name,
        description=scenario.description,
        updated_at=scenario.updated_at,
    )


def _with_standard(payload: dict[str, Any]) -> dict[str, Any]:
    """Scenarios saved before the standard became required were all DVB-S2."""
    carrier = payload.get("carrier")
    if isinstance(carrier, dict) and "standard" not in carrier:
        return {**payload, "carrier": {**carrier, "standard": "DVB-S2"}}
    return payload


def _full(scenario: Scenario) -> ScenarioOut:
    assert scenario.created_at is not None
    try:
        request: BudgetRequest | None = BudgetRequest.model_validate(_with_standard(scenario.payload))
    except ValidationError:  # сохранён в старом формате (бюджет одной станции)
        request = None
    return ScenarioOut(
        **_summary(scenario).model_dump(),
        created_at=scenario.created_at,
        request=request,
        legacy=request is None,
    )


def _to_domain(body: ScenarioIn) -> Scenario:
    return Scenario(
        name=body.name.strip(),
        description=body.description,
        payload=body.request.model_dump(mode="json"),
    )


def _not_found(scenario_id: int) -> HTTPException:
    return HTTPException(status_code=404, detail=f"Scenario {scenario_id} not found")


@router.get("/scenarios", response_model=list[ScenarioSummary])
def list_scenarios(repository: ScenarioRepository = Depends(get_scenario_repository)) -> list[ScenarioSummary]:
    """Saved scenarios, most recently changed first."""
    return [_summary(s) for s in repository.list_scenarios()]


@router.post("/scenarios", response_model=ScenarioOut, status_code=201)
def create_scenario(
    body: ScenarioIn, repository: ScenarioRepository = Depends(get_scenario_repository)
) -> ScenarioOut:
    try:
        return _full(repository.add(_to_domain(body)))
    except ScenarioNameTaken as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/scenarios/{scenario_id}", response_model=ScenarioOut)
def get_scenario(
    scenario_id: int, repository: ScenarioRepository = Depends(get_scenario_repository)
) -> ScenarioOut:
    scenario = repository.get(scenario_id)
    if scenario is None:
        raise _not_found(scenario_id)
    return _full(scenario)


@router.put("/scenarios/{scenario_id}", response_model=ScenarioOut)
def update_scenario(
    scenario_id: int,
    body: ScenarioIn,
    repository: ScenarioRepository = Depends(get_scenario_repository),
) -> ScenarioOut:
    try:
        updated = repository.update(scenario_id, _to_domain(body))
    except ScenarioNameTaken as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if updated is None:
        raise _not_found(scenario_id)
    return _full(updated)


@router.delete("/scenarios/{scenario_id}", status_code=204)
def delete_scenario(
    scenario_id: int, repository: ScenarioRepository = Depends(get_scenario_repository)
) -> Response:
    if not repository.delete(scenario_id):
        raise _not_found(scenario_id)
    return Response(status_code=204)
