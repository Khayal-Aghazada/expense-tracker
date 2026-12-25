from fastapi import APIRouter, Depends, Response, status

from app.deps import get_client_ip, get_notification_service
from app.schemas.notification import NotificationListOut, NotificationPage
from app.services.notification import NotificationService

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


@router.get("", response_model=NotificationListOut)
def list_notifications(page: NotificationPage = Depends(), service: NotificationService = Depends(get_notification_service)) -> NotificationListOut:
    return service.list_visible(page)


@router.post("/read-all", status_code=status.HTTP_204_NO_CONTENT)
def read_all(service: NotificationService = Depends(get_notification_service), ip: str | None = Depends(get_client_ip)) -> Response:
    service.read_all(ip)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/dismiss-all", status_code=status.HTTP_204_NO_CONTENT)
def dismiss_all(service: NotificationService = Depends(get_notification_service), ip: str | None = Depends(get_client_ip)) -> Response:
    service.dismiss_all(ip)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{notification_id}/read", status_code=status.HTTP_204_NO_CONTENT)
def read(notification_id: int, service: NotificationService = Depends(get_notification_service), ip: str | None = Depends(get_client_ip)) -> Response:
    service.read(notification_id, ip)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{notification_id}/dismiss", status_code=status.HTTP_204_NO_CONTENT)
def dismiss(notification_id: int, service: NotificationService = Depends(get_notification_service), ip: str | None = Depends(get_client_ip)) -> Response:
    service.dismiss(notification_id, ip)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
