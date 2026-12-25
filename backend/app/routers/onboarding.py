from fastapi import APIRouter, Depends

from app.deps import get_client_ip, get_onboarding_service, get_principal
from app.schemas.onboarding import OnboardingOut, OnboardingStepIn
from app.services.auth import Principal
from app.services.onboarding import OnboardingService

router = APIRouter(prefix="/api/account/onboarding", tags=["onboarding"])


@router.get("", response_model=OnboardingOut)
def get_state(principal: Principal = Depends(get_principal), service: OnboardingService = Depends(get_onboarding_service)) -> OnboardingOut:
    return service.state(principal.user)


@router.post("/step", response_model=OnboardingOut)
def save_step(
    payload: OnboardingStepIn,
    principal: Principal = Depends(get_principal),
    service: OnboardingService = Depends(get_onboarding_service),
    ip: str | None = Depends(get_client_ip),
) -> OnboardingOut:
    return service.save_step(principal.user, payload.step, ip)


@router.post("/complete", response_model=OnboardingOut)
def complete(
    principal: Principal = Depends(get_principal),
    service: OnboardingService = Depends(get_onboarding_service),
    ip: str | None = Depends(get_client_ip),
) -> OnboardingOut:
    return service.complete(principal.user, ip)


@router.post("/skip", response_model=OnboardingOut)
def skip(
    principal: Principal = Depends(get_principal),
    service: OnboardingService = Depends(get_onboarding_service),
    ip: str | None = Depends(get_client_ip),
) -> OnboardingOut:
    return service.skip(principal.user, ip)


@router.post("/restart", response_model=OnboardingOut)
def restart(
    principal: Principal = Depends(get_principal),
    service: OnboardingService = Depends(get_onboarding_service),
    ip: str | None = Depends(get_client_ip),
) -> OnboardingOut:
    return service.restart(principal.user, ip)
