from sqlalchemy import Integer, String, event
from sqlalchemy.orm import Mapped, mapped_column

from app.database import StateBase

INITIAL_TICKERS = [
    "GTLB", "TEAM", "TTD", "NVDA", "RKLB", "PLTR", "APP", "HOOD", "TSLA",
    "AAPL", "ORCL", "META", "AMZN", "NFLX", "MSFT",
    "XRP-USD", "WFTM-USD", "ETH-USD", "BTC-USD", "AAOI",
]  # fmt: skip


class ShoeTicker(StateBase):
    """A ticker whose ratios with the others are searched for shoes."""

    __tablename__ = "shoe_tickers"

    ticker: Mapped[str] = mapped_column(String(16), primary_key=True)
    position: Mapped[int] = mapped_column(Integer)


@event.listens_for(ShoeTicker.__table__, "after_create")
def _add_initial_tickers(table, connection, **_):
    # Only when the table is first made, so tickers removed later stay removed.
    connection.execute(table.insert(), [{"ticker": t, "position": i} for i, t in enumerate(INITIAL_TICKERS)])
