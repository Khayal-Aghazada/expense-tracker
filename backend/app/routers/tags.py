from fastapi import APIRouter, Depends, Response, status

from app.deps import get_client_ip, get_tag_service
from app.schemas.tag import TagMerge, TagOut, TagRename
from app.services.tag import TagService

router = APIRouter(prefix="/api/tags", tags=["tags"])


@router.get("", response_model=list[TagOut])
def list_tags(service: TagService = Depends(get_tag_service)) -> list[TagOut]:
    return service.list_all()


@router.patch("/{tag_id}", response_model=TagOut)
def rename_tag(
    tag_id: int,
    payload: TagRename,
    service: TagService = Depends(get_tag_service),
    ip: str | None = Depends(get_client_ip),
) -> TagOut:
    return service.rename(tag_id, payload, ip)


@router.post("/{tag_id}/merge", response_model=TagOut)
def merge_tag(
    tag_id: int,
    payload: TagMerge,
    service: TagService = Depends(get_tag_service),
    ip: str | None = Depends(get_client_ip),
) -> TagOut:
    return service.merge(tag_id, payload, ip)


@router.delete("/{tag_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_tag(tag_id: int, service: TagService = Depends(get_tag_service), ip: str | None = Depends(get_client_ip)) -> Response:
    service.delete(tag_id, ip)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
