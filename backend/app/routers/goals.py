from fastapi import APIRouter, Depends, Response, status

from app.deps import get_goal_service, get_goal_totals_service, refresh_notifications
from app.schemas.goal import GoalOut, GoalQuery, GoalTotalsOut, GoalWrite
from app.services.goal import GoalService
from app.services.goal_totals import GoalTotalsService

router = APIRouter(prefix="/api/goals", tags=["goals"])


@router.get("", response_model=list[GoalOut])
def list_goals(query: GoalQuery = Depends(), service: GoalService = Depends(get_goal_service)) -> list[GoalOut]:
    return service.list_all(query.status)


@router.get("/totals", response_model=GoalTotalsOut)
def goal_totals(service: GoalTotalsService = Depends(get_goal_totals_service)) -> GoalTotalsOut:
    return service.build()


@router.post("", response_model=GoalOut, status_code=status.HTTP_201_CREATED, dependencies=[refresh_notifications])
def create_goal(payload: GoalWrite, service: GoalService = Depends(get_goal_service)) -> GoalOut:
    return service.create(payload)


@router.get("/{goal_id}", response_model=GoalOut)
def get_goal(goal_id: int, service: GoalService = Depends(get_goal_service)) -> GoalOut:
    return service.get(goal_id)


@router.put("/{goal_id}", response_model=GoalOut, dependencies=[refresh_notifications])
def update_goal(goal_id: int, payload: GoalWrite, service: GoalService = Depends(get_goal_service)) -> GoalOut:
    return service.update(goal_id, payload)


@router.post("/{goal_id}/achieve", response_model=GoalOut, dependencies=[refresh_notifications])
def achieve_goal(goal_id: int, service: GoalService = Depends(get_goal_service)) -> GoalOut:
    return service.achieve(goal_id)


@router.delete("/{goal_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[refresh_notifications])
def delete_goal(goal_id: int, service: GoalService = Depends(get_goal_service)) -> Response:
    service.delete(goal_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
