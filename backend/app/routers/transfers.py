from fastapi import APIRouter, Depends, Response, status

from app.deps import get_client_ip, get_transfer_service
from app.schemas.transfer import TransferCreate, TransferOut, TransferQuery, TransferUpdate
from app.services.transfer import TransferService

router = APIRouter(prefix="/api/transfers", tags=["transfers"])


@router.get("", response_model=list[TransferOut])
def list_transfers(query: TransferQuery = Depends(), service: TransferService = Depends(get_transfer_service)) -> list[TransferOut]:
    return service.list_all(query)


@router.post("", response_model=TransferOut, status_code=status.HTTP_201_CREATED)
def create_transfer(
    payload: TransferCreate,
    service: TransferService = Depends(get_transfer_service),
    ip: str | None = Depends(get_client_ip),
) -> TransferOut:
    return service.create(payload, ip)


@router.get("/{transfer_id}", response_model=TransferOut)
def get_transfer(transfer_id: int, service: TransferService = Depends(get_transfer_service)) -> TransferOut:
    return service.get(transfer_id)


@router.put("/{transfer_id}", response_model=TransferOut)
def update_transfer(
    transfer_id: int,
    payload: TransferUpdate,
    service: TransferService = Depends(get_transfer_service),
    ip: str | None = Depends(get_client_ip),
) -> TransferOut:
    return service.update(transfer_id, payload, ip)


@router.delete("/{transfer_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_transfer(
    transfer_id: int,
    service: TransferService = Depends(get_transfer_service),
    ip: str | None = Depends(get_client_ip),
) -> Response:
    service.delete(transfer_id, ip)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
