from datetime import datetime

from sqlalchemy import JSON, DateTime, Float, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import StateBase


class PatternSettings(StateBase):
    """Detection settings changed from their defaults. One row."""

    __tablename__ = "pattern_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    overrides: Mapped[dict] = mapped_column(JSON)


class PatternExample(StateBase):
    """A detection the user accepted or rejected, with the lines it was judged on, for training."""

    __tablename__ = "pattern_examples"
    __table_args__ = (UniqueConstraint("symbol", "timeframe", "peak_time"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(450))
    timeframe: Mapped[str] = mapped_column(String(8))
    start_time: Mapped[int] = mapped_column(Integer)
    end_time: Mapped[int] = mapped_column(Integer)
    peak_time: Mapped[int] = mapped_column(Integer)
    accepted: Mapped[int] = mapped_column(Integer)  # 1 accepted, 0 rejected
    overall: Mapped[float] = mapped_column(Float)
    scores: Mapped[dict] = mapped_column(JSON)
    features: Mapped[dict] = mapped_column(JSON)
    lines: Mapped[dict] = mapped_column(JSON)  # time, adx, plus_di, minus_di
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp())
