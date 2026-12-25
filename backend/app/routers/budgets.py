from fastapi import APIRouter, Depends, Response, status

from app.deps import get_budget_service, get_client_ip, refresh_notifications
from app.schemas.budget import BudgetCreate, BudgetOut, BudgetStatusOut, BudgetUpdate
from app.services.budget import BudgetService

router = APIRouter(prefix="/api/budgets", tags=["budgets"])


@router.get("", response_model=list[BudgetOut])
def list_budgets(service: BudgetService = Depends(get_budget_service)) -> list[BudgetOut]:
    return service.list_all()


@router.get("/status", response_model=BudgetStatusOut)
def budget_status(service: BudgetService = Depends(get_budget_service)) -> BudgetStatusOut:
    return service.status()


@router.post("", response_model=BudgetOut, status_code=status.HTTP_201_CREATED, dependencies=[refresh_notifications])
def create_budget(
    payload: BudgetCreate,
    service: BudgetService = Depends(get_budget_service),
    ip: str | None = Depends(get_client_ip),
) -> BudgetOut:
    return service.create(payload, ip)


@router.put("/{budget_id}", response_model=BudgetOut, dependencies=[refresh_notifications])
def update_budget(
    budget_id: int,
    payload: BudgetUpdate,
    service: BudgetService = Depends(get_budget_service),
    ip: str | None = Depends(get_client_ip),
) -> BudgetOut:
    return service.update(budget_id, payload, ip)


@router.delete("/{budget_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[refresh_notifications])
def delete_budget(
    budget_id: int,
    service: BudgetService = Depends(get_budget_service),
    ip: str | None = Depends(get_client_ip),
) -> Response:
    service.delete(budget_id, ip)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
