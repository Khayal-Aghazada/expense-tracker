from fastapi import APIRouter, Depends, Response, status

from app.deps import get_category_service
from app.schemas.category import CategoryCreate, CategoryOrder, CategoryOut
from app.services.category import CategoryService

router = APIRouter(prefix="/api/categories", tags=["categories"])


@router.get("", response_model=list[CategoryOut])
def list_categories(service: CategoryService = Depends(get_category_service)) -> list[CategoryOut]:
    return service.list_all()


@router.post("", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
def create_category(payload: CategoryCreate, service: CategoryService = Depends(get_category_service)) -> CategoryOut:
    return service.add(payload)


@router.put("/order", response_model=list[CategoryOut])
def reorder_categories(payload: CategoryOrder, service: CategoryService = Depends(get_category_service)) -> list[CategoryOut]:
    return service.reorder(payload)


@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(category_id: int, service: CategoryService = Depends(get_category_service)) -> Response:
    service.delete(category_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
