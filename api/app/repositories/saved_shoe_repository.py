import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.saved_shoe import SavedShoe


class SavedShoeRepository:
    def __init__(self, db: Session):
        self.db = db

    def all(self) -> list[SavedShoe]:
        """Most recently saved first."""
        return list(self.db.scalars(select(SavedShoe).order_by(SavedShoe.saved_at.desc(), SavedShoe.id)))

    def save(self, results: list[dict]) -> None:
        """Add these results. One already saved for the same ratio, timeframe and direction is brought up to date."""
        saved = {(s.ratio, s.timeframe, s.direction): s for s in self.all()}
        now = int(time.time())
        for result in results:
            key = (result["ratio"], result["timeframe"], result.get("direction", "forward"))
            if key not in saved:
                saved[key] = SavedShoe()
                self.db.add(saved[key])
            for name, value in result.items():
                setattr(saved[key], name, value)
            saved[key].saved_at = now
        self.db.commit()

    def remove(self, ids: list[int]) -> None:
        wanted = set(ids)
        for shoe in self.all():
            if shoe.id in wanted:
                self.db.delete(shoe)
        self.db.commit()
