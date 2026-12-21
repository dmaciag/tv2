from sqlalchemy import Float, Integer, LargeBinary, String
from sqlalchemy.orm import Mapped, deferred, mapped_column

from app.database import StateBase


class SavedShapeRun(StateBase):
    """A run of the Shapes page the user kept, as it was when saved."""

    __tablename__ = "shape_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    ticker_list: Mapped[str] = mapped_column(String(800))  # separated by spaces
    searched: Mapped[int] = mapped_column(Integer)
    found: Mapped[int] = mapped_column(Integer)
    best: Mapped[float] = mapped_column(Float)
    saved_at: Mapped[int] = mapped_column(Integer)
    packed_rows: Mapped[bytes] = deferred(mapped_column(LargeBinary))  # JSON, compressed

    @property
    def tickers(self) -> list[str]:
        return self.ticker_list.split()
