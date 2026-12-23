from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from app.routers.symbol_router import get_symbol_service
from app.schemas.ratio_match import PairChart, PairRequest, RatioMatchOptions, RatioMatchRequest, RatioMatchStock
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
            service.run_preset(data.numerators, data.denominators, data.target_timeframes)
            if data.presets else service.run(data.historical, data.numerators, data.denominators)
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
            data.target_tf, data.reference_tf, data.end_aligned, data.mode, data.preset,
        )  # fmt: skip
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err)) from err
