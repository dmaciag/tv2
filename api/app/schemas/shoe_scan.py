from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.patterns.ratios import Direction, Timeframe


class ShoeRow(BaseModel):
    """One ratio on one timeframe."""

    ratio: str = Field(..., examples=["TTD/(APP^0.5*RKLB^0.5)"])
    timeframe: Timeframe
    direction: Direction = "forward"
    has_shoe: bool
    shoe_count: int
    latest_start: int = Field(..., description="Dates of the most recent shoe, Unix seconds")
    latest_end: int
    latest_status: Literal["completed", "developing"]
    latest_score: float


class SavedShoeRow(ShoeRow):
    """A row the user kept, as it was when saved."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    has_shoe: bool = True
    saved_at: int = Field(..., description="Unix seconds")


class ShoeRowsToSave(BaseModel):
    rows: list[ShoeRow]


class SavedShoesToRemove(BaseModel):
    ids: list[int]


class ShoeScanError(BaseModel):
    name: str = Field(..., description="The ticker or ratio left out")
    message: str


class ShoeScanProgress(BaseModel):
    """One step of a run. The run is complete when `done` reaches `total`."""

    done: int
    total: int
    no_shoe_count: int = Field(..., description="Ratios so far, by timeframe, that have no shoe and get no row")
    rows: list[ShoeRow] = []
    errors: list[ShoeScanError] = []


class ShoeTickers(BaseModel):
    tickers: list[str]
    ratio_count: int = Field(..., description="Ratios these tickers make")
    timeframe_count: int
