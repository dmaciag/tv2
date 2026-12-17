from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.pattern import PatternExample, PatternSettings

SETTINGS_ID = 1


class PatternRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_overrides(self) -> dict:
        row = self.db.get(PatternSettings, SETTINGS_ID)
        return row.overrides if row else {}

    def set_overrides(self, overrides: dict) -> None:
        self.db.merge(PatternSettings(id=SETTINGS_ID, overrides=overrides))
        self.db.commit()

    def examples(
        self, symbol: str | None = None, timeframe: str | None = None, accepted: bool | None = None
    ) -> list[PatternExample]:
        query = select(PatternExample).order_by(PatternExample.id)
        if symbol is not None:
            query = query.where(PatternExample.symbol == symbol)
        if timeframe is not None:
            query = query.where(PatternExample.timeframe == timeframe)
        if accepted is not None:
            query = query.where(PatternExample.accepted == int(accepted))
        return list(self.db.scalars(query))

    def save_example(self, example: PatternExample) -> PatternExample:
        """Add an example, replacing an earlier verdict on the same peak."""
        existing = self.db.scalar(
            select(PatternExample).where(
                PatternExample.symbol == example.symbol,
                PatternExample.timeframe == example.timeframe,
                PatternExample.peak_time == example.peak_time,
            )
        )
        if existing:
            example.id = existing.id
        saved = self.db.merge(example)
        self.db.commit()
        self.db.refresh(saved)
        return saved

    def delete_example(self, example_id: int) -> bool:
        example = self.db.get(PatternExample, example_id)
        if example is None:
            return False
        self.db.delete(example)
        self.db.commit()
        return True
