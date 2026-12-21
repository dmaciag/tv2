import json
import time
import zlib

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.shape_run import SavedShapeRun


class ShapeRunRepository:
    def __init__(self, db: Session):
        self.db = db

    def all(self) -> list[SavedShapeRun]:
        """Most recently saved first."""
        return list(self.db.scalars(select(SavedShapeRun).order_by(SavedShapeRun.id.desc())))

    def get(self, run_id: int) -> SavedShapeRun | None:
        return self.db.get(SavedShapeRun, run_id)

    def rows(self, run: SavedShapeRun) -> list[dict]:
        return json.loads(zlib.decompress(run.packed_rows))

    def save(self, name: str, tickers: list[str], searched: int, rows: list[dict]) -> SavedShapeRun:
        run = SavedShapeRun(
            name=name,
            ticker_list=" ".join(tickers),
            searched=searched,
            found=len(rows),
            best=max((r["rating"] for r in rows), default=0),
            saved_at=int(time.time()),
            packed_rows=zlib.compress(json.dumps(rows).encode(), 9),
        )
        self.db.add(run)
        self.db.commit()
        return run

    def remove(self, run_id: int) -> None:
        run = self.get(run_id)
        if run:
            self.db.delete(run)
            self.db.commit()
