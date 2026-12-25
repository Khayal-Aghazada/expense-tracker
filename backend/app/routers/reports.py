from fastapi import APIRouter, Depends, Response, status

from app.deps import get_client_ip, get_report_service
from app.schemas.auth import MessageOut
from app.schemas.period import CurrencyRange, RequiredRange, TagReportRange
from app.schemas.report import TagReportOut, TopOut
from app.services.report import ReportService

router = APIRouter(prefix="/api/reports", tags=["reports"])

QUEUED_MESSAGE = "Report queued"


@router.get("/top", response_model=TopOut)
def top_transactions(query: CurrencyRange = Depends(), service: ReportService = Depends(get_report_service)) -> TopOut:
    return service.top(query)


@router.get("/tag", response_model=TagReportOut)
def tag_report(query: TagReportRange = Depends(), service: ReportService = Depends(get_report_service)) -> TagReportOut:
    return service.tag_report(query)


@router.get("/pdf")
def download_pdf(
    period: RequiredRange = Depends(),
    service: ReportService = Depends(get_report_service),
    ip: str | None = Depends(get_client_ip),
) -> Response:
    file = service.pdf(period, ip)
    return Response(file.content, media_type=file.media_type, headers={"Content-Disposition": f'attachment; filename="{file.filename}"'})


@router.post("/email", response_model=MessageOut, status_code=status.HTTP_202_ACCEPTED)
def email_report(
    period: RequiredRange,
    service: ReportService = Depends(get_report_service),
    ip: str | None = Depends(get_client_ip),
) -> MessageOut:
    service.email(period, ip)
    return MessageOut(detail=QUEUED_MESSAGE)
