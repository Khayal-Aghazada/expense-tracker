from fastapi import APIRouter, Depends, Query, Response

from app.config import Settings
from app.deps import get_app_settings, get_client_ip, get_export_service, get_import_service, get_principal, read_import_upload
from app.schemas.data import BackupStatus, ExportFormat, ImportReport
from app.schemas.transaction import TransactionFilter
from app.services.backup import last_backup_at
from app.services.export import ExportService
from app.services.importer import ImportService

router = APIRouter(prefix="/api/data", tags=["data"])


@router.post("/import/preview", response_model=ImportReport)
def preview_import(upload: bytes = Depends(read_import_upload), service: ImportService = Depends(get_import_service)) -> ImportReport:
    return service.preview(upload)


@router.post("/import", response_model=ImportReport)
def confirm_import(
    upload: bytes = Depends(read_import_upload),
    service: ImportService = Depends(get_import_service),
    ip: str | None = Depends(get_client_ip),
) -> ImportReport:
    return service.confirm(upload, ip)


@router.get("/export")
def export_transactions(
    file_format: ExportFormat = Query(alias="format"),
    query: TransactionFilter = Depends(),
    service: ExportService = Depends(get_export_service),
    ip: str | None = Depends(get_client_ip),
) -> Response:
    file = service.export(query, file_format, ip)
    return Response(file.content, media_type=file.media_type, headers={"Content-Disposition": f'attachment; filename="{file.filename}"'})


@router.get("/export/debts")
def export_debts(
    file_format: ExportFormat = Query(alias="format"),
    service: ExportService = Depends(get_export_service),
    ip: str | None = Depends(get_client_ip),
) -> Response:
    file = service.export_debts(file_format, ip)
    return Response(file.content, media_type=file.media_type, headers={"Content-Disposition": f'attachment; filename="{file.filename}"'})


@router.get("/backup-status", response_model=BackupStatus, dependencies=[Depends(get_principal)])
def backup_status(settings: Settings = Depends(get_app_settings)) -> BackupStatus:
    return BackupStatus(last_backup_at=last_backup_at(settings))
