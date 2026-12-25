from fastapi import APIRouter, Depends, status

from app.deps import get_anomaly_service, get_client_ip, get_transaction_service, refresh_notifications
from app.schemas.anomaly import FlagOut
from app.schemas.transaction import BulkDeleteOut, BulkIds, TransactionCreate, TransactionOut, TransactionQuery, TransactionUpdate
from app.services.anomalies import AnomalyService
from app.services.transaction import TransactionService

router = APIRouter(prefix="/api/transactions", tags=["transactions"])


@router.get("", response_model=list[TransactionOut])
def list_transactions(query: TransactionQuery = Depends(), service: TransactionService = Depends(get_transaction_service)) -> list[TransactionOut]:
    return service.list_all(query)


@router.post("", response_model=TransactionOut, status_code=status.HTTP_201_CREATED, dependencies=[refresh_notifications])
def create_transaction(payload: TransactionCreate, service: TransactionService = Depends(get_transaction_service)) -> TransactionOut:
    return service.create(payload)


@router.post("/check", response_model=list[FlagOut])
def check_transaction(
    payload: TransactionCreate,
    exclude_id: int | None = None,
    service: AnomalyService = Depends(get_anomaly_service),
) -> list[FlagOut]:
    return service.check(payload, exclude_id)


@router.post("/bulk-delete", response_model=BulkDeleteOut)
def bulk_delete_transactions(
    payload: BulkIds,
    service: TransactionService = Depends(get_transaction_service),
    ip: str | None = Depends(get_client_ip),
) -> BulkDeleteOut:
    return service.delete_many(payload.ids, ip)


@router.post("/bulk-undo", response_model=list[TransactionOut])
def undo_bulk_delete(payload: BulkIds, service: TransactionService = Depends(get_transaction_service)) -> list[TransactionOut]:
    return service.restore_many(payload.ids)


@router.get("/{transaction_id}", response_model=TransactionOut)
def get_transaction(transaction_id: int, service: TransactionService = Depends(get_transaction_service)) -> TransactionOut:
    return service.get(transaction_id)


@router.post("/{transaction_id}/dismiss-flags", response_model=TransactionOut)
def dismiss_transaction_flags(transaction_id: int, service: TransactionService = Depends(get_transaction_service)) -> TransactionOut:
    return service.dismiss_flags(transaction_id)


@router.put("/{transaction_id}", response_model=TransactionOut, dependencies=[refresh_notifications])
def update_transaction(
    transaction_id: int,
    payload: TransactionUpdate,
    service: TransactionService = Depends(get_transaction_service),
) -> TransactionOut:
    return service.update(transaction_id, payload)


@router.delete("/{transaction_id}", response_model=BulkDeleteOut, dependencies=[refresh_notifications])
def delete_transaction(
    transaction_id: int,
    service: TransactionService = Depends(get_transaction_service),
    ip: str | None = Depends(get_client_ip),
) -> BulkDeleteOut:
    return service.delete_many([transaction_id], ip)
