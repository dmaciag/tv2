from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_state_db
from app.patterns import PatternConfig
from app.repositories.pattern_repository import PatternRepository
from app.schemas.pattern import (
    PatternExampleCreate,
    PatternExampleRead,
    PatternScan,
    PatternScanRequest,
    PatternSettingsRead,
)
from app.services.pattern_service import ExampleNotFoundError, PatternService

router = APIRouter(prefix="/api/patterns", tags=["patterns"])


def get_pattern_service(db: Session = Depends(get_state_db)) -> PatternService:
    return PatternService(PatternRepository(db))


@router.post("/scan", response_model=PatternScan)
def scan(data: PatternScanRequest, service: PatternService = Depends(get_pattern_service)):
    """Find every ADX shoe in these bars. ADX and DMI are calculated from the bars themselves."""
    return service.scan(data.symbol, data.timeframe, data.candles, data.direction)


@router.get("/config", response_model=PatternSettingsRead)
def get_config(service: PatternService = Depends(get_pattern_service)):
    return PatternSettingsRead(values=service.get_config(), fields=service.setting_fields())


@router.put("/config", response_model=PatternSettingsRead)
def set_config(data: PatternConfig, service: PatternService = Depends(get_pattern_service)):
    """Replace the settings. Anything left out goes back to its default."""
    return PatternSettingsRead(values=service.set_config(data), fields=service.setting_fields())


@router.get("/examples", response_model=list[PatternExampleRead])
def list_examples(service: PatternService = Depends(get_pattern_service)):
    """Every accepted and rejected pattern with its ADX, +DI and -DI lines: the training set for a model."""
    return service.list_examples()


@router.post("/examples", response_model=PatternExampleRead, status_code=status.HTTP_201_CREATED)
def add_example(data: PatternExampleCreate, service: PatternService = Depends(get_pattern_service)):
    return service.add_example(data)


@router.delete("/examples/{example_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_example(example_id: int, service: PatternService = Depends(get_pattern_service)):
    try:
        service.delete_example(example_id)
    except ExampleNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Example not found")
