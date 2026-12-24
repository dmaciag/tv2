from fastapi import APIRouter

from app.schemas.chart_matching import MatchRequest, MatchResponse
from app.services import chart_matching_service

router = APIRouter(prefix="/api/chart-matching", tags=["chart matching"])


@router.post("", response_model=MatchResponse)
def match(data: MatchRequest) -> MatchResponse:
    """The shapes the open charts share, on price, MACD, ADX and +DI − −DI."""
    return chart_matching_service.match(data.charts)
