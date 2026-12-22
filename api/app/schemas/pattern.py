from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.patterns import PatternConfig
from app.patterns.ratios import Direction, Timeframe
from app.schemas.symbol import Candle

Label = Literal["accepted", "rejected"]


class PatternScanRequest(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=450)
    timeframe: Timeframe = Field(..., description="Shoes are looked for on these only")
    candles: list[Candle] = Field(..., min_length=1, description="Bars of this timeframe, in time order")
    direction: Direction = "forward"


class PatternScores(BaseModel):
    """Each 0 to 100."""

    overall: float
    climb: float
    top: float
    hold: float
    plateau: float
    smoothness: float
    di: float
    taper: float
    reference: float


class Crossover(BaseModel):
    time: int
    kind: Literal["plus_above_minus", "minus_above_plus"]


class SecondaryPeak(BaseModel):
    time: int
    value: float = Field(..., description="ADX there")
    rise: float = Field(..., description="Rise into it, as a share of the primary peak's prominence")


class PatternLines(BaseModel):
    """The indicator lines inside the pattern, one value per bar."""

    time: list[int]
    adx: list[float]
    plus_di: list[float]
    minus_di: list[float]

    @model_validator(mode="after")
    def same_length(self):
        if not len(self.time) == len(self.adx) == len(self.plus_di) == len(self.minus_di) >= 2:
            raise ValueError("The lines must have the same number of bars, at least 2")
        return self


class PatternDetection(BaseModel):
    symbol: str
    timeframe: str
    direction: Direction = "forward"
    start: int
    end: int
    low: float = Field(..., description="Lowest value of the three lines in the pattern")
    high: float
    status: Literal["completed", "developing"]
    detected_at: int = Field(..., description="First bar on which it qualified, using only bars up to then")
    completed_at: int | None
    scores: PatternScores
    primary_peak: int
    top_start: int
    top_end: int
    plateau_start: int
    plateau_end: int
    plateau_height: float = Field(..., description="Average height as a share of the peak's prominence")
    plateau_duration: float = Field(..., description="Share of the pattern's bars")
    plateau_to_top: float = Field(..., description="Length of the plateau in lengths of the first top")
    area_ratio: float = Field(..., description="Area right of the peak over area left of it")
    crossovers: list[Crossover]
    late_crossover: int | None = Field(..., description="When +DI crossed above -DI after the plateau began")
    secondary_peak: SecondaryPeak | None
    events: dict[str, int | None]
    features: dict[str, float]
    reasons: list[str]
    lines: PatternLines
    example_id: int | None = None
    label: Label | None = None


class PatternScan(BaseModel):
    symbol: str
    timeframe: str
    patterns: list[PatternDetection]


class PatternExampleCreate(BaseModel):
    label: Label
    pattern: PatternDetection


class PatternExampleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    symbol: str
    timeframe: str
    start_time: int
    end_time: int
    peak_time: int
    label: Label
    overall: float
    scores: dict[str, float]
    features: dict[str, float]
    lines: PatternLines
    created_at: datetime


class PatternSettingField(BaseModel):
    group: str
    key: str
    description: str
    type: Literal["number", "integer", "boolean"]
    default: Any
    minimum: float | None = None
    maximum: float | None = None


class PatternSettingsRead(BaseModel):
    values: PatternConfig
    fields: list[PatternSettingField]
