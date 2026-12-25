from fastapi import APIRouter, Depends, Response, status

from app.deps import get_client_ip, get_recurring_service, get_reminder_service, refresh_notifications
from app.schemas.recurring import RecurringOut, RecurringPaidOut, RecurringPay, RecurringWrite, RemindersSentOut
from app.services.recurring import RecurringService
from app.services.reminder import ReminderService

router = APIRouter(prefix="/api/recurring", tags=["recurring"])


@router.get("", response_model=list[RecurringOut])
def list_bills(service: RecurringService = Depends(get_recurring_service)) -> list[RecurringOut]:
    return service.list_all()


@router.post("", response_model=RecurringOut, status_code=status.HTTP_201_CREATED, dependencies=[refresh_notifications])
def create_bill(payload: RecurringWrite, service: RecurringService = Depends(get_recurring_service)) -> RecurringOut:
    return service.create(payload)


@router.post("/reminders/send", response_model=RemindersSentOut)
def send_reminders(service: ReminderService = Depends(get_reminder_service)) -> RemindersSentOut:
    return RemindersSentOut(sent=service.send(force=True))


@router.get("/{bill_id}", response_model=RecurringOut)
def get_bill(bill_id: int, service: RecurringService = Depends(get_recurring_service)) -> RecurringOut:
    return service.get(bill_id)


@router.put("/{bill_id}", response_model=RecurringOut, dependencies=[refresh_notifications])
def update_bill(bill_id: int, payload: RecurringWrite, service: RecurringService = Depends(get_recurring_service)) -> RecurringOut:
    return service.update(bill_id, payload)


@router.post("/{bill_id}/pay", response_model=RecurringOut, dependencies=[refresh_notifications])
def pay_bill(bill_id: int, service: RecurringService = Depends(get_recurring_service)) -> RecurringOut:
    return service.mark_paid(bill_id)


@router.post("/{bill_id}/pay-with-transaction", response_model=RecurringPaidOut, dependencies=[refresh_notifications])
def pay_bill_with_transaction(
    bill_id: int,
    payload: RecurringPay,
    ip: str | None = Depends(get_client_ip),
    service: RecurringService = Depends(get_recurring_service),
) -> RecurringPaidOut:
    return service.pay_with_transaction(bill_id, payload, ip)


@router.delete("/{bill_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[refresh_notifications])
def delete_bill(bill_id: int, service: RecurringService = Depends(get_recurring_service)) -> Response:
    service.delete(bill_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
