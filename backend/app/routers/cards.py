from fastapi import APIRouter, Depends, Response, status

from app.deps import get_card_service
from app.schemas.card import CardCreate, CardNumberOut, CardOrder, CardOut, CardUpdate, DriftOut
from app.services.card import CardService

router = APIRouter(prefix="/api/cards", tags=["cards"])


@router.get("", response_model=list[CardOut])
def list_cards(service: CardService = Depends(get_card_service)) -> list[CardOut]:
    return service.list_all()


@router.post("", response_model=CardOut, status_code=status.HTTP_201_CREATED)
def create_card(payload: CardCreate, service: CardService = Depends(get_card_service)) -> CardOut:
    return service.create(payload)


@router.put("/order", response_model=list[CardOut])
def reorder_cards(payload: CardOrder, service: CardService = Depends(get_card_service)) -> list[CardOut]:
    return service.reorder(payload.ids)


@router.get("/drift", response_model=list[DriftOut])
def card_drift(service: CardService = Depends(get_card_service)) -> list[DriftOut]:
    return service.drift()


@router.patch("/{card_id}", response_model=CardOut)
def update_card(card_id: int, payload: CardUpdate, service: CardService = Depends(get_card_service)) -> CardOut:
    return service.update(card_id, payload.model_dump(exclude_unset=True))


@router.delete("/{card_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_card(card_id: int, service: CardService = Depends(get_card_service)) -> Response:
    service.delete(card_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{card_id}/number", response_model=CardNumberOut)
def reveal_card_number(card_id: int, service: CardService = Depends(get_card_service)) -> CardNumberOut:
    return CardNumberOut(number=service.reveal_number(card_id))
