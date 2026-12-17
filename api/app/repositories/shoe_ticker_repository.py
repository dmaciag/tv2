from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.shoe_ticker import ShoeTicker


class ShoeTickerRepository:
    def __init__(self, db: Session):
        self.db = db

    def tickers(self) -> list[str]:
        return list(self.db.scalars(select(ShoeTicker.ticker).order_by(ShoeTicker.position, ShoeTicker.ticker)))
