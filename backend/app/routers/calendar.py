from fastapi import APIRouter, Depends

from app.deps import get_calendar_service
from app.schemas.calendar import CalendarDayDetailOut, CalendarDayQuery, CalendarOut, CalendarQuery
from app.services.calendar import CalendarService

router = APIRouter(prefix="/api/calendar", tags=["calendar"])


@router.get("", response_model=CalendarOut)
def calendar_month(query: CalendarQuery = Depends(), service: CalendarService = Depends(get_calendar_service)) -> CalendarOut:
    return service.month(query.month)


@router.get("/day", response_model=CalendarDayDetailOut)
def calendar_day(query: CalendarDayQuery = Depends(), service: CalendarService = Depends(get_calendar_service)) -> CalendarDayDetailOut:
    return service.day(query.date)
