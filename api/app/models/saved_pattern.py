from sqlalchemy import Integer, String, UniqueConstraint, event
from sqlalchemy.orm import Mapped, mapped_column

from app.database import StateBase


class SavedPattern(StateBase):
    """A historical pattern for Recognize: a pair and the bar size its formation is found at.

    Each side is its tickers, sorted and joined with '*', so a pair is the same pair however it was typed. No pair is
    saved twice at one timeframe.
    """

    __tablename__ = "saved_patterns"
    __table_args__ = (UniqueConstraint("numerators", "denominators", "timeframe", name="uq_saved_pattern"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    numerators: Mapped[str] = mapped_column(String(40))
    denominators: Mapped[str] = mapped_column(String(40))
    timeframe: Mapped[str] = mapped_column(String(4))


@event.listens_for(SavedPattern.__table__, "after_create")
def _add_initial_pattern(table, connection, **_):
    # Only when the table is first made, so a deleted pattern stays deleted.
    connection.execute(table.insert(), [{"numerators": "SNDK", "denominators": "RKLB", "timeframe": "8H"}])
