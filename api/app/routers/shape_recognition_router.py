from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from app.routers.symbol_router import get_symbol_service
from app.schemas.shape_recognition import (
    RecognitionOptions,
    RecognitionRequest,
    RecognitionShape,
    RecognitionStock,
    SelfCheck,
)
from app.services.shape_recognition_service import MAX_BASKET, ShapeRecognitionService
from app.services.symbol_service import SymbolService
from app.shape_recognition.library import shapes
from app.shape_recognition.match import TIMEFRAMES
from app.shape_recognition.stocks import STOCKS

router = APIRouter(prefix="/api/shape-recognition", tags=["shape recognition"])


def get_service(symbols: SymbolService = Depends(get_symbol_service)) -> ShapeRecognitionService:
    return ShapeRecognitionService(symbols)


@router.get("/options", response_model=RecognitionOptions)
def get_options():
    return RecognitionOptions(
        stocks=[RecognitionStock(ticker=t, label=label, name=name) for t, label, name in STOCKS],
        shapes=[RecognitionShape(id=s.id, name=s.name, children={p: list(c) for p, c in s.children.items()}) for s in shapes()],
        timeframes=list(TIMEFRAMES),
        max_basket=MAX_BASKET,
    )


@router.post("/run")
async def run(data: RecognitionRequest, request: Request, service: ShapeRecognitionService = Depends(get_service)):
    """Streams one RecognitionProgress as JSON per line, so the page can show how far it has got."""

    async def lines():
        steps = service.run(
            data.numerators, data.denominators, data.timeframes, data.shapes, data.min_similarity, data.historical
        )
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


@router.get("/self-check", response_model=list[SelfCheck])
def self_check(service: ShapeRecognitionService = Depends(get_service)):
    """Each shape's own examples, searched for on their own charts under the rules. Each should find itself."""
    return service.self_check()
