from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.indicator import IndicatorResult
from app.schemas.symbol import Candle
from app.shapes.bars import ShapeTimeframe

MAX_TICKERS = 80


class ShapeStock(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ticker: str
    label: str
    name: str
    unavailable: str | None = Field(None, description="Why it can't be picked")


class ShapeOptions(BaseModel):
    stocks: list[ShapeStock]
    max_tickers: int
    max_basket: int = Field(..., description="The most tickers below the line")
    timeframe_count: int
    record: dict | None = Field(None, description="How past patterns turned out, by rating")


class ShapeRunRequest(BaseModel):
    tickers: list[str] = Field(..., max_length=MAX_TICKERS, examples=[["RKLB", "TTD", "TEAM"]])
    min_rating: float = Field(0, ge=0, le=100, description="Reversals rated lower are counted but not sent")


class ShapeRow(BaseModel):
    """The possible reversal one ratio shows on one timeframe. Times are Unix seconds, and scores 0 to 100."""

    model_config = ConfigDict(from_attributes=True)

    ratio: str = Field(..., max_length=200)
    timeframe: ShapeTimeframe
    status: Literal["confirmed", "forming"]
    rating: float = Field(..., description="How good a bottom it looks. Not a chance of going up")
    word: str = Field(..., max_length=20)
    score: float = Field(..., description="How well it keeps the rules")
    price_score: float
    macd_score: float
    adx_score: float
    likeness: float = Field(..., description="To the closest labeled screenshot")
    similar: bool = Field(True, description="Whether that screenshot is alike at all; runs saved before had no such flag")
    price_likeness: float
    macd_likeness: float
    adx_likeness: float
    price_why: str = Field("", max_length=200, description="What sets price apart from the screenshot's")
    macd_why: str = Field("", max_length=200)
    adx_why: str = Field("", max_length=200)
    like_title: str = Field(..., max_length=200)
    like_timeframe: str = Field(..., max_length=8)
    like_image: str = Field(..., max_length=200)
    price_shape: str = Field(..., max_length=100)
    macd_shape: str = Field(..., max_length=100)
    adx_shape: str = Field(..., max_length=100)
    start: int
    top: int
    low: int
    end: int
    bars: int
    bars_ago: int
    change_since: float


class ShapeScanError(BaseModel):
    name: str
    message: str


class ShapeScanProgress(BaseModel):
    """One step of a run. The run is complete when `done` reaches `total`."""

    done: int
    total: int
    low_count: int = Field(0, description="Reversals so far rated under the least asked for, and left out")
    rows: list[ShapeRow] = []
    errors: list[ShapeScanError] = []


class ShapeRunToSave(BaseModel):
    name: str = Field("", max_length=80)
    tickers: list[str] = Field(..., max_length=MAX_TICKERS)
    searched: int
    rows: list[ShapeRow]


class ShapeRunSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    tickers: list[str]
    searched: int
    found: int
    best: float
    saved_at: int


class ShapeRun(ShapeRunSummary):
    rows: list[ShapeRow]


class ShapeBox(BaseModel):
    panel: Literal["price", "macd", "adx"]
    name: str = Field(..., description='"1" is the yellow box of its panel, and the rest are its children')
    start: int
    end: int
    low: float
    high: float
    shape: str


class ShapeLeg(BaseModel):
    """A numbered line of best fit along MACD."""

    piece: str
    number: int
    start: int
    end: int
    from_value: float
    to_value: float
    fit: float = Field(..., description="R squared")


class ShapeOutline(BaseModel):
    """The yellow boxes from the top on, squeezed to one size, as they are when two charts are compared."""

    price: list[float] = Field(..., description="0 is the lowest and 1 the highest price")
    macd: list[float] = Field(..., description="-1 is the deepest MACD")
    adx: list[float] = Field(..., description="1 is the highest ADX")
    lead: list[float] = Field(..., description="How far -DI is above +DI, against the widest lead")


class ShapeSide(BaseModel):
    """One of two charts beside each other. Without a pattern to draw it has no boxes, and `note` says why."""

    title: str
    timeframe: str
    labeled: bool = Field(False, description="Whether this is the screenshot itself, with the boxes drawn by hand")
    note: str = ""
    candles: list[Candle] = []
    indicators: list[IndicatorResult] = []
    boxes: list[ShapeBox] = []
    legs: list[ShapeLeg] = []
    outline: ShapeOutline | None = None
    start: int | None = None
    end: int | None = None
    top: int | None = None
    bars: int | None = Field(None, description="From top to end: how much detail the pattern is drawn in")
    score: float | None = Field(None, description="How well it keeps the rules, or None where they can't be applied")


class ShapePanel(BaseModel):
    panel: Literal["price", "macd", "adx"]
    score: float | None
    likeness: float | None
    why: str


class ShapeComparison(BaseModel):
    """A ratio beside the screenshot it looks like, each on a timeframe of its own."""

    left: ShapeSide
    right: ShapeSide
    status: Literal["confirmed", "forming"] | None
    rating: float | None
    word: str | None
    likeness: float | None
    similar: bool = Field(False, description="Whether the two are alike at all")
    same_detail: str | None = Field(None, description="The timeframe that gives the left chart about as many bars as the right")
    panels: list[ShapePanel]
