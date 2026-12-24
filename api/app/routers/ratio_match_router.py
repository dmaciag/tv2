from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from app.database import get_state_db
from app.models.saved_pattern import SavedPattern
from app.repositories.saved_pattern_repository import DuplicatePatternError, SavedPatternRepository
from app.routers.symbol_router import get_symbol_service
from app.schemas.ratio_match import (
    PairChart, PairRequest, PatternTimeframe, RatioMatchOptions, RatioMatchRequest, RatioMatchStock, RatioPreset,
    SavedPatternOut,
)  # fmt: skip
from app.services.pattern_recognition_service import MAX_BASKET, PatternRecognitionService
from app.services.symbol_service import SymbolService
from app.shape_recognition.stocks import STOCKS

router = APIRouter(prefix="/api/ratio-match", tags=["ratio match"])

# The historical side: the tickers whose ratios formed a direction and reversed it.
HISTORICAL = ["TSLA", "CHGG", "NVDA", "APP", "MRNA", "AMZN", "SNDK", "RKLB"]
# The current side's numerators. Figma trades as FIG, Salesforce as CRM.
NUMERATORS = ["TEAM", "CHGG", "GTLB", "TTD", "FIG", "FVRR", "TSLA", "AMZN", "CRM"]


def get_service(symbols: SymbolService = Depends(get_symbol_service)) -> PatternRecognitionService:
    return PatternRecognitionService(symbols)


def _stocks(tickers: list[str]) -> list[RatioMatchStock]:
    labels = {t: label for t, label, _ in STOCKS}
    return [RatioMatchStock(ticker=t, label=labels.get(t, t)) for t in tickers]


@router.get("/options", response_model=RatioMatchOptions)
def get_options():
    return RatioMatchOptions(
        historical=_stocks(HISTORICAL),
        numerators=_stocks(NUMERATORS),
        denominators=[RatioMatchStock(ticker=t, label=label) for t, label, _ in STOCKS],
        max_basket=MAX_BASKET,
    )


@router.post("/run")
async def run(data: RatioMatchRequest, request: Request, service: PatternRecognitionService = Depends(get_service)):
    """Streams one RatioMatchProgress as JSON per line, so the page can show how far it has got."""

    async def lines():
        steps = (
            service.run_preset(data.presets, data.numerators, data.denominators, data.target_timeframes)
            if data.presets else service.run(data.historical, data.numerators, data.denominators, data.target_timeframes)
        )
        try:
            while not await request.is_disconnected():  # the server does not say when the page stops listening
                step = await run_in_threadpool(next, steps, None)
                if step is None:
                    break
                yield step.model_dump_json() + "\n"
        finally:
            steps.close()  # ends the worker processes

    return StreamingResponse(lines(), media_type="application/x-ndjson")


@router.post("/pair", response_model=PairChart)
def pair(data: PairRequest, service: PatternRecognitionService = Depends(get_service)):
    try:
        return service.pair(
            (data.target_numerator, tuple(data.target_denominators)),
            (data.reference_numerator, tuple(data.reference_denominators)),
            data.target_tf, data.reference_tf, data.end_aligned, data.mode, data.preset, data.reference_timeframe,
        )  # fmt: skip
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err)) from err


def get_patterns(db: Session = Depends(get_state_db)) -> SavedPatternRepository:
    return SavedPatternRepository(db)


def _out(p: SavedPattern) -> SavedPatternOut:
    return SavedPatternOut(
        id=p.id, numerators=p.numerators.split("*"), denominators=p.denominators.split("*"), timeframe=p.timeframe
    )


DUPLICATE = "That pair is already saved at that timeframe"


@router.get("/patterns", response_model=list[SavedPatternOut])
def list_patterns(patterns: SavedPatternRepository = Depends(get_patterns)):
    """The saved historical patterns, oldest first."""
    return [_out(p) for p in patterns.all()]


@router.post("/patterns", response_model=SavedPatternOut, status_code=status.HTTP_201_CREATED)
def add_pattern(data: RatioPreset, patterns: SavedPatternRepository = Depends(get_patterns)):
    try:
        return _out(patterns.add(data.numerators, data.denominators, data.timeframe))
    except DuplicatePatternError as err:
        raise HTTPException(status.HTTP_409_CONFLICT, DUPLICATE) from err


@router.patch("/patterns/{pattern_id}", response_model=SavedPatternOut)
def retime_pattern(pattern_id: int, data: PatternTimeframe, patterns: SavedPatternRepository = Depends(get_patterns)):
    pattern = patterns.get(pattern_id)
    if pattern is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such pattern")
    try:
        return _out(patterns.retime(pattern, data.timeframe))
    except DuplicatePatternError as err:
        raise HTTPException(status.HTTP_409_CONFLICT, DUPLICATE) from err


@router.delete("/patterns/{pattern_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_pattern(pattern_id: int, patterns: SavedPatternRepository = Depends(get_patterns)):
    pattern = patterns.get(pattern_id)
    if pattern is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such pattern")
    patterns.delete(pattern)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
