from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.ipo import Ipo


class IpoRepository:
    def __init__(self, db: Session):
        self.db = db

    def all(self) -> list[Ipo]:
        return list(self.db.scalars(select(Ipo).order_by(Ipo.date)))

    def add(self, ipos: list[Ipo]) -> None:
        self.db.add_all(ipos)
        self.db.commit()
