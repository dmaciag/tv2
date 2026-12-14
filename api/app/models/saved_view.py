from datetime import datetime

from sqlalchemy import DateTime, Integer, String, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import StateBase


class SavedView(StateBase):
    __tablename__ = "saved_views"
    __table_args__ = (UniqueConstraint("ticker", "interval", "ticker2", "join_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticker: Mapped[str] = mapped_column(String(200))
    interval: Mapped[str] = mapped_column(String(8))
    # Dual charts: `ticker` up to `join_date`, then `ticker2`. Empty strings for an ordinary view
    # (not NULL, which SQLite would treat as never equal in the unique constraint).
    ticker2: Mapped[str] = mapped_column(String(200), default="", server_default=text("''"))
    join_date: Mapped[str] = mapped_column(String(10), default="", server_default=text("''"))
    range_from: Mapped[int] = mapped_column(Integer)
    range_to: Mapped[int] = mapped_column(Integer)
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class PanelDefault(StateBase):
    """The saved view a chart panel opens with when the page loads."""

    __tablename__ = "panel_defaults"

    panel: Mapped[str] = mapped_column(String(16), primary_key=True)
    view_id: Mapped[int] = mapped_column(Integer)
