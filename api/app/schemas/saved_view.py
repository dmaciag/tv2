from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.chart_state import ChartRef, TimeRange


class SavedViewWrite(ChartRef, TimeRange):
    pass


class SavedViewRead(SavedViewWrite):
    id: int
    position: int
    updated_at: datetime


class SavedViewOrder(BaseModel):
    ids: list[int] = Field(..., description="Saved view ids, top row first")
