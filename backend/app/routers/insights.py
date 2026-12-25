from fastapi import APIRouter, Depends

from app.deps import get_insights_service
from app.schemas.insight import InsightsOut, InsightsQuery
from app.services.insights import InsightsService

router = APIRouter(prefix="/api/insights", tags=["insights"])


@router.get("", response_model=InsightsOut)
def insights(query: InsightsQuery = Depends(), service: InsightsService = Depends(get_insights_service)) -> InsightsOut:
    return service.build(query.month)
