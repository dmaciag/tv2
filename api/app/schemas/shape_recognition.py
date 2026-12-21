from pydantic import BaseModel, Field, model_validator

MAX_COMPOSITE = 2  # tickers in the numerator when it is one composite


class RecognitionStock(BaseModel):
    ticker: str
    label: str
    name: str


class RecognitionShape(BaseModel):
    id: str
    name: str
    children: dict[str, list[str]]  # panel: names of its child shapes


class RecognitionOptions(BaseModel):
    stocks: list[RecognitionStock]
    shapes: list[RecognitionShape]
    timeframes: list[str]
    max_basket: int


class RecognitionRequest(BaseModel):
    # Not historical: one or two tickers, together one composite, and the shape looked for is the one forming now.
    # Historical: each numerator on its own, and the shapes looked for are at the start of each chart, before its boom.
    numerators: list[str] = Field(..., min_length=1, max_length=60)
    denominators: list[str] = Field(..., min_length=1, max_length=60)
    timeframes: list[str] = Field(..., min_length=1)
    shapes: list[str] = Field(..., min_length=1)  # ids of the library shapes to look for
    min_similarity: float = Field(0, ge=0, le=100)
    historical: bool = False

    @model_validator(mode="after")
    def _composite_is_small(self):
        if not self.historical and len(self.numerators) > MAX_COMPOSITE:
            raise ValueError(f"Without historical, the numerator is one composite of at most {MAX_COMPOSITE} tickers")
        return self


class RecognitionRow(BaseModel):
    """One ratio's range against one shape, at one level, on its timeframe most like it. Times are Unix seconds."""

    ratio: str
    timeframe: str
    level: str  # "denoised" or "granular"
    shape: str
    shape_name: str
    shape_timeframe: str
    similarity: float  # price × MACD × rough likeness
    price: float  # the whole range
    macd: float
    rough: float
    child_price: float  # its child shapes
    child_macd: float
    price_name: str
    macd_name: str
    price_children: str
    macd_children: str
    names_alike: int
    names_total: int
    macd_names_match: bool
    start: int
    end: int
    price_splits: list[int]
    macd_splits: list[int]
    bars: int
    bars_ago: int
    span: str  # "history" or "whole"
    bottom: int | None
    boom: int | None


class RecognitionError(BaseModel):
    name: str
    message: str


class RecognitionProgress(BaseModel):
    done: int
    total: int
    below_count: int = 0  # found, but less alike than asked for, so not sent
    rows: list[RecognitionRow] = []
    errors: list[RecognitionError] = []


class SelfCheck(BaseModel):
    """Whether one of a shape's own examples is found again under the rules."""

    shape: str
    ratio: str
    timeframe: str
    found: bool
    overlap: float  # share of the example's bars the picked range covers
    similarity: float | None
    message: str
