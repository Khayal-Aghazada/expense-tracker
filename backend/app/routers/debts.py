from fastapi import APIRouter, Depends, Response, status

from app.deps import get_client_ip, get_debt_service, refresh_notifications
from app.schemas.debt import DebtFilter, DebtOut, DebtSummaryOut, DebtUpdate, DebtWrite, RepaymentCreate
from app.services.debt import DebtService

router = APIRouter(prefix="/api/debts", tags=["debts"])


@router.get("", response_model=list[DebtOut])
def list_debts(query: DebtFilter = Depends(), service: DebtService = Depends(get_debt_service)) -> list[DebtOut]:
    return service.list_all(query)


@router.post("", response_model=DebtOut, status_code=status.HTTP_201_CREATED, dependencies=[refresh_notifications])
def create_debt(payload: DebtWrite, service: DebtService = Depends(get_debt_service), ip: str | None = Depends(get_client_ip)) -> DebtOut:
    return service.create(payload, ip)


@router.get("/summary", response_model=DebtSummaryOut)
def debt_summary(service: DebtService = Depends(get_debt_service)) -> DebtSummaryOut:
    return service.summary()


@router.get("/{debt_id}", response_model=DebtOut)
def get_debt(debt_id: int, service: DebtService = Depends(get_debt_service)) -> DebtOut:
    return service.get(debt_id)


@router.put("/{debt_id}", response_model=DebtOut, dependencies=[refresh_notifications])
def update_debt(
    debt_id: int,
    payload: DebtUpdate,
    service: DebtService = Depends(get_debt_service),
    ip: str | None = Depends(get_client_ip),
) -> DebtOut:
    return service.update(debt_id, payload, ip)


@router.delete("/{debt_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[refresh_notifications])
def delete_debt(debt_id: int, service: DebtService = Depends(get_debt_service), ip: str | None = Depends(get_client_ip)) -> Response:
    service.delete(debt_id, ip)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{debt_id}/repayments", response_model=DebtOut, status_code=status.HTTP_201_CREATED, dependencies=[refresh_notifications])
def add_repayment(
    debt_id: int,
    payload: RepaymentCreate,
    service: DebtService = Depends(get_debt_service),
    ip: str | None = Depends(get_client_ip),
) -> DebtOut:
    return service.add_repayment(debt_id, payload, ip)


@router.delete("/{debt_id}/repayments/{repayment_id}", response_model=DebtOut, dependencies=[refresh_notifications])
def delete_repayment(
    debt_id: int,
    repayment_id: int,
    service: DebtService = Depends(get_debt_service),
    ip: str | None = Depends(get_client_ip),
) -> DebtOut:
    return service.delete_repayment(debt_id, repayment_id, ip)
