from fastapi import APIRouter, Depends

from app.deps import get_dashboard_service
from app.schemas.dashboard import DashboardOut
from app.schemas.period import CurrencyRange
from app.services.dashboard import DashboardService

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("", response_model=DashboardOut)
def dashboard(query: CurrencyRange = Depends(), service: DashboardService = Depends(get_dashboard_service)) -> DashboardOut:
    return service.build(query)
