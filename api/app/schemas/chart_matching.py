from typing import Literal

from pydantic import BaseModel, Field

Kind = Literal["price", "macd", "adx", "di"]
Pane = Literal["price", "macd", "adx"]


class MatchChart(BaseModel):
    """One open chart: its bars and indicator lines, all on the same times. A missing value is null."""

    id: str
    label: str
    times: list[int]  # bar times, Unix seconds
    close: list[float]
    high: list[float]
    low: list[float]
    macd: list[float | None] = []
    adx: list[float | None] = []
    plus_di: list[float | None] = []
    minus_di: list[float | None] = []
    # Only the bars on screen are matched.
    start: int | None = None
    end: int | None = None


class MatchRequest(BaseModel):
    charts: list[MatchChart] = Field(..., max_length=4)


class MatchBox(BaseModel):
    start: int
    end: int
    low: float
    high: float
    label: str
    color: str
    dashed: bool = False


class MatchMember(BaseModel):
    chart: str
    start: int
    end: int
    children: list[int]  # children in each piece
    child_names: list[str] = []  # rise, drop, double top, double bottom; a move: rise, drop, drop to double bottom, ...


class MatchGroup(BaseModel):
    letter: str
    color: str
    kind: Kind
    legs: list[str]  # rise, flat or fall
    similarity: float  # 0..1, the worst of the tests
    members: list[MatchMember]
    missing: list[str]  # chart labels without this shape
    closest: str  # the test the members agree on most
    weakest: str  # the test that decides the score
    explanation: str


class ChartBoxes(BaseModel):
    price: list[MatchBox] = []
    macd: list[MatchBox] = []
    adx: list[MatchBox] = []


class MatchResponse(BaseModel):
    groups: list[MatchGroup]
    charts: dict[str, ChartBoxes]
