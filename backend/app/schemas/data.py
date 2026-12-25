from datetime import datetime
from enum import StrEnum

from app.schemas.base import ORMModel


class ExportFormat(StrEnum):
    CSV = "csv"
    XLSX = "xlsx"
    PDF = "pdf"


class ImportIssue(ORMModel):
    line: int
    code: str
    detail: str | None


class ImportReport(ORMModel):
    new: int
    duplicate: int
    invalid: int
    issues: list[ImportIssue]


class BackupStatus(ORMModel):
    last_backup_at: datetime | None
