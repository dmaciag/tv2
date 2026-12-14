from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_state_db
from app.repositories.fib_repository import FibRepository
from app.schemas.fib import FibLevel, FibLevels
from app.services.fib_service import FibService

router = APIRouter(prefix="/api/fib-levels", tags=["fib levels"])


def get_fib_service(db: Session = Depends(get_state_db)) -> FibService:
    return FibService(FibRepository(db))


def _response(levels: list[tuple[float, str]]) -> FibLevels:
    return FibLevels(levels=[FibLevel(level=level, color=color) for level, color in levels])


@router.get("", response_model=FibLevels)
def get_levels(service: FibService = Depends(get_fib_service)):
    return _response(service.get_levels())


@router.put("", response_model=FibLevels)
def set_levels(data: FibLevels, service: FibService = Depends(get_fib_service)):
    return _response(service.set_levels([(item.level, item.color) for item in data.levels]))
