from sqlalchemy import Float, Integer, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import StateBase


class SavedShoe(StateBase):
    """A result of a shoe scan the user kept, as it was when saved. Times are Unix seconds."""

    __tablename__ = "saved_shoes"
    __table_args__ = (UniqueConstraint("ratio", "timeframe", "direction"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ratio: Mapped[str] = mapped_column(String(450))
    timeframe: Mapped[str] = mapped_column(String(8))
    direction: Mapped[str] = mapped_column(String(8), server_default=text("'forward'"), default="forward")
    shoe_count: Mapped[int] = mapped_column(Integer)
    latest_start: Mapped[int] = mapped_column(Integer)
    latest_end: Mapped[int] = mapped_column(Integer)
    latest_status: Mapped[str] = mapped_column(String(16))
    latest_score: Mapped[float] = mapped_column(Float)
    saved_at: Mapped[int] = mapped_column(Integer)
