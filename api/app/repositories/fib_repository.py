from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.fib_level import FibLevel


class FibRepository:
    def __init__(self, db: Session):
        self.db = db

    def all(self) -> list[FibLevel]:
        return list(self.db.scalars(select(FibLevel).order_by(FibLevel.level)))

    def replace(self, levels: list[tuple[float, str]]) -> None:
        self.db.execute(delete(FibLevel))
        self.db.add_all(FibLevel(level=level, color=color) for level, color in levels)
        self.db.commit()
