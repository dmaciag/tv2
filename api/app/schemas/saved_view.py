from datetime import datetime

from pydantic import BaseModel, Field, model_validator

from app.schemas.chart_state import ChartRef, TimeRange


class SavedViewWrite(ChartRef, TimeRange):
    ticker2: str = Field("", max_length=200, description="Dual chart: the second ticker or formula")
    join_date: str = Field("", pattern=r"^(\d{4}-\d{2}-\d{2})?$", description="Dual chart: yyyy-mm-dd")

    @model_validator(mode="after")
    def check_dual(self):
        if bool(self.ticker2) != bool(self.join_date):
            raise ValueError("'ticker2' and 'join_date' go together")
        return self


class SavedViewRead(SavedViewWrite):
    id: int
    position: int
    updated_at: datetime


class PanelDefaultWrite(BaseModel):
    view_id: int | None = Field(..., description="Saved view to open in this panel; null for none")


class SavedViewOrder(BaseModel):
    ids: list[int] = Field(..., description="Saved view ids, top row first")
