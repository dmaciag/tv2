from typing import Literal

from pydantic import BaseModel, Field


class RatioMatchStock(BaseModel):
    ticker: str
    label: str


class RatioMatchOptions(BaseModel):
    historical: list[RatioMatchStock]
    numerators: list[RatioMatchStock]
    denominators: list[RatioMatchStock]
    max_basket: int


class RatioMatchRequest(BaseModel):
    historical: list[str] = Field(..., min_length=2, max_length=20)  # the tickers whose ratios are the references
    numerators: list[str] = Field(..., min_length=1, max_length=60)
    denominators: list[str] = Field(..., min_length=1, max_length=60)


class RatioMatchRow(BaseModel):
    """A weekly-grid result or a separate five-swing formation."""

    mode: Literal["weekly", "five_swing"] = "weekly"
    target_start: int | None = None
    rejection_error: float | None = None
    target: str
    target_numerator: str
    target_denominators: list[str]
    target_weeks: int  # weekly closes in its full history
    reference: str
    reference_numerator: str
    reference_denominators: list[str]
    reference_weeks: int  # through its turn
    direction: str  # of the target's dominant leg: BEAR or BULL
    mirrored: bool  # BULL is measured on 1/R
    target_tf: int  # weeks per bar
    reference_tf: int  # session-reset hours in five_swing mode, otherwise weeks
    mean_error: float  # E, the mean of the four below; a distance, not a percentage
    price_error: float
    macd_error: float
    level_error: float
    timing_error: float
    price_r: float
    macd_r: float
    price_pass: bool  # price error <= 0.12 and price r >= 0.90, at these bar sizes
    strict_match: bool  # some bar sizes pass the price gate with complete sequences on both sides
    complete_pairs: int  # of the 64, with complete sequences and crossovers on both sides
    end_target_tf: int | None  # the winner when bars are grouped back from the last week
    end_reference_tf: int | None
    end_mean_error: float | None
    winner_changes: bool
    pivot: int  # the reference's turn: Monday, Unix seconds
    reversal: float  # the reference's last close against its turn
    target_lead: float  # bars from the MACD low to the price low
    reference_lead: float


class RatioMatchError(BaseModel):
    name: str
    message: str


class RatioMatchProgress(BaseModel):
    done: int
    total: int
    references: int | None = None
    skipped: int = 0  # current ratios with no comparison
    rows: list[RatioMatchRow] = []
    errors: list[RatioMatchError] = []


class PairRequest(BaseModel):
    mode: Literal["weekly", "five_swing"] = "weekly"
    target_numerator: str
    target_denominators: list[str] = Field(..., min_length=1, max_length=3)
    reference_numerator: str
    reference_denominators: list[str] = Field(..., min_length=1, max_length=3)
    target_tf: int = Field(..., ge=1, le=8)
    reference_tf: int = Field(..., ge=1, le=8)
    end_aligned: bool = False


class PairSide(BaseModel):
    timeframe: str | None = None
    swings: list[int] = []
    price_pivots: list[int] = []
    rejection: int | None = None
    name: str
    weeks: int  # zero for session bars, use timeframe for display
    mirrored: bool
    times: list[int]  # bar starts
    closes: list[float]  # the actual ratio
    measured: list[float]  # what the events are found on: 1/R when mirrored
    macd: list[float | None]
    signal: list[float | None]
    events: dict[str, int | None] | None  # p, i, j, m, c, l
    reason: str  # why there are no events


class PairChart(BaseModel):
    direction: str
    current: PairSide
    historical: PairSide
    pivot: int
