from fastapi import APIRouter, Response, status

router = APIRouter()

FAVICON_CACHE = "public, max-age=86400"


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    return Response(status_code=status.HTTP_204_NO_CONTENT, headers={"Cache-Control": FAVICON_CACHE})
