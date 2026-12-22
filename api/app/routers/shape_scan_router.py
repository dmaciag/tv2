from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy.orm import Session

from app.arithmetic.expression import ExpressionError
from app.database import get_state_db
from app.repositories.shape_run_repository import ShapeRunRepository
from app.routers.symbol_router import get_symbol_service
from app.schemas.shape_scan import (
    MAX_TICKERS,
    ShapeComparison,
    ShapeOptions,
    ShapeRun,
    ShapeRunRequest,
    ShapeRunSummary,
    ShapeRunToSave,
)
from app.services.shape_scan_service import ShapeScanService
from app.services.symbol_service import InvalidTickerError, NoMarketDataError, SymbolService
from app.shapes.bars import SHAPE_TIMEFRAMES, ChartTimeframe, ShapeTimeframe
from app.shapes.likeness import references
from app.shapes.rating import record
from app.shapes.scan import MAX_BASKET
from app.shapes.stocks import STOCKS

router = APIRouter(prefix="/api/shape-scan", tags=["shape scan"])

EXAMPLES = Path(__file__).resolve().parents[1] / "shapes" / "example_images"  # the labeled screenshots


def get_shape_scan_service(symbols: SymbolService = Depends(get_symbol_service)) -> ShapeScanService:
    return ShapeScanService(symbols)


def get_shape_runs(db: Session = Depends(get_state_db)) -> ShapeRunRepository:
    return ShapeRunRepository(db)


@router.get("/options", response_model=ShapeOptions)
def get_options():
    return ShapeOptions(
        stocks=STOCKS,
        max_tickers=MAX_TICKERS,
        max_basket=MAX_BASKET,
        timeframe_count=len(SHAPE_TIMEFRAMES),
        record=record(),
    )


@router.post("/run")
async def run(data: ShapeRunRequest, request: Request, service: ShapeScanService = Depends(get_shape_scan_service)):
    """Streams one ShapeScanProgress as JSON per line, so the page can show how far it has got."""

    async def lines():
        steps = service.run(data.tickers, data.min_rating)
        try:
            # The server does not say when the page stops listening.
            while not await request.is_disconnected():
                step = await run_in_threadpool(next, steps, None)
                if step is None:
                    break
                yield step.model_dump_json() + "\n"
        finally:
            steps.close()  # ends the worker processes

    return StreamingResponse(lines(), media_type="application/x-ndjson")


@router.get("/compare", response_model=ShapeComparison)
def compare(
    ratio: str = Query(..., max_length=200),
    timeframe: ShapeTimeframe = Query(..., description="The one the run found the pattern on"),
    top: int = Query(..., description="When the pattern's top was, Unix seconds"),
    end: int = Query(..., description="When the pattern ended, Unix seconds"),
    image: str = Query(..., max_length=200, description="The screenshot to put beside it"),
    left: ChartTimeframe = Query(..., description="The timeframe to show the ratio on"),
    right: ChartTimeframe | None = Query(None, description="The same for the screenshot's ratio. Leave out for the screenshot"),
    service: ShapeScanService = Depends(get_shape_scan_service),
):
    """A ratio and the screenshot it looks like, each on any timeframe, with boxes and scores worked out again."""
    if not _is_example(image):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such screenshot")
    try:
        return service.compare(ratio, timeframe, top, end, image, left, right)
    except ExpressionError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e))
    except InvalidTickerError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Not a ticker: {e}")
    except NoMarketDataError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No market data for {e}")


def _is_example(image: str) -> bool:
    return image in {r["image"] for r in references().items}


@router.get("/examples/{image}")
def get_example(image: str):
    """A labeled screenshot."""
    if not _is_example(image) or not (EXAMPLES / image).exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such screenshot")
    return FileResponse(EXAMPLES / image)


@router.get("/saved", response_model=list[ShapeRunSummary])
def list_saved(runs: ShapeRunRepository = Depends(get_shape_runs)):
    return runs.all()


@router.post("/saved", response_model=list[ShapeRunSummary])
def save(data: ShapeRunToSave, runs: ShapeRunRepository = Depends(get_shape_runs)):
    """Keeps a run, and returns every saved one."""
    runs.save(data.name.strip(), data.tickers, data.searched, [row.model_dump() for row in data.rows])
    return runs.all()


@router.get("/saved/{run_id}", response_model=ShapeRun)
def get_saved(run_id: int, runs: ShapeRunRepository = Depends(get_shape_runs)):
    found = runs.get(run_id)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That run is no longer saved")
    return ShapeRun(**ShapeRunSummary.model_validate(found).model_dump(), rows=runs.rows(found))


@router.delete("/saved/{run_id}", response_model=list[ShapeRunSummary])
def remove_saved(run_id: int, runs: ShapeRunRepository = Depends(get_shape_runs)):
    runs.remove(run_id)
    return runs.all()
