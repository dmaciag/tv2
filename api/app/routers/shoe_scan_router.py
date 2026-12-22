from fastapi import APIRouter, Depends, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.database import get_state_db
from app.patterns.ratios import DEFAULT_TIMEFRAMES, Direction, Timeframe, ratios
from app.repositories.saved_shoe_repository import SavedShoeRepository
from app.repositories.shoe_ticker_repository import ShoeTickerRepository
from app.routers.pattern_router import get_pattern_service
from app.routers.symbol_router import get_symbol_service
from app.schemas.shoe_scan import SavedShoeRow, SavedShoesToRemove, ShoeRowsToSave, ShoeTickers
from app.services.pattern_service import PatternService
from app.services.shoe_scan_service import ShoeScanService
from app.services.symbol_service import SymbolService

router = APIRouter(prefix="/api/shoe-scan", tags=["shoe scan"])


def get_shoe_scan_service(
    db: Session = Depends(get_state_db),
    symbols: SymbolService = Depends(get_symbol_service),
    patterns: PatternService = Depends(get_pattern_service),
) -> ShoeScanService:
    return ShoeScanService(ShoeTickerRepository(db), symbols, patterns)


def get_saved_shoes(db: Session = Depends(get_state_db)) -> SavedShoeRepository:
    return SavedShoeRepository(db)


@router.get("/saved", response_model=list[SavedShoeRow])
def list_saved(saved: SavedShoeRepository = Depends(get_saved_shoes)):
    return saved.all()


@router.post("/saved", response_model=list[SavedShoeRow])
def save(data: ShoeRowsToSave, saved: SavedShoeRepository = Depends(get_saved_shoes)):
    """Keeps these rows, and returns everything saved."""
    saved.save([row.model_dump(exclude={"has_shoe"}) for row in data.rows])
    return saved.all()


@router.post("/saved/remove", response_model=list[SavedShoeRow])
def remove_saved(data: SavedShoesToRemove, saved: SavedShoeRepository = Depends(get_saved_shoes)):
    saved.remove(data.ids)
    return saved.all()


@router.get("/tickers", response_model=ShoeTickers)
def get_tickers(
    only: list[str] | None = Query(None, alias="tickers", description="Count the ratios of just these"),
    service: ShoeScanService = Depends(get_shoe_scan_service),
):
    tickers = service.tickers(only)
    count = sum(1 for _ in ratios(tickers))
    return ShoeTickers(tickers=tickers, ratio_count=count, timeframe_count=len(DEFAULT_TIMEFRAMES))


@router.post("/run")
async def run(
    request: Request,
    force: bool = Query(False, description="Re-download every ticker from yfinance first"),
    only: list[str] | None = Query(None, alias="tickers", description="Search the ratios of just these"),
    directions: list[Direction] | None = Query(None, description="Forward and/or reverse shoes; both if left out"),
    timeframes: list[Timeframe] | None = Query(None, description="Bar sizes to look on; 1d and 1wk if left out"),
    service: ShoeScanService = Depends(get_shoe_scan_service),
):
    """Streams one ShoeScanProgress as JSON per line, so the page can show how far it has got."""

    async def lines():
        steps = service.run(force, only, directions, timeframes)
        try:
            # The server does not say when the page stops listening, and a run can take many minutes.
            while not await request.is_disconnected():
                step = await run_in_threadpool(next, steps, None)
                if step is None:
                    break
                yield step.model_dump_json() + "\n"
        finally:
            steps.close()  # ends the worker processes

    return StreamingResponse(lines(), media_type="application/x-ndjson")
