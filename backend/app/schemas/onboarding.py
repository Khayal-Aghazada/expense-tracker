from pydantic import Field

from app.schemas.base import ORMModel, StrictModel

ONBOARDING_STEPS = 4


class OnboardingStepIn(StrictModel):
    step: int = Field(ge=1, le=ONBOARDING_STEPS)


class OnboardingOut(ORMModel):
    completed: bool
    step: int
