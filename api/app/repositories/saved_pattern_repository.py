from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.saved_pattern import SavedPattern


class DuplicatePatternError(Exception):
    pass


def side(tickers: list[str]) -> str:
    return "*".join(sorted(t.strip().upper() for t in tickers))


class SavedPatternRepository:
    def __init__(self, db: Session):
        self.db = db

    def all(self) -> list[SavedPattern]:
        return list(self.db.scalars(select(SavedPattern).order_by(SavedPattern.id)))

    def get(self, pattern_id: int) -> SavedPattern | None:
        return self.db.get(SavedPattern, pattern_id)

    def add(self, numerators: list[str], denominators: list[str], timeframe: str) -> SavedPattern:
        pattern = SavedPattern(numerators=side(numerators), denominators=side(denominators), timeframe=timeframe)
        self.db.add(pattern)
        return self._commit(pattern)

    def retime(self, pattern: SavedPattern, timeframe: str) -> SavedPattern:
        pattern.timeframe = timeframe
        return self._commit(pattern)

    def delete(self, pattern: SavedPattern) -> None:
        self.db.delete(pattern)
        self.db.commit()

    def _commit(self, pattern: SavedPattern) -> SavedPattern:
        try:
            self.db.commit()
        except IntegrityError as error:
            self.db.rollback()
            raise DuplicatePatternError from error
        self.db.refresh(pattern)
        return pattern
