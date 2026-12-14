from collections.abc import Sequence

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models.saved_view import PanelDefault, SavedView


class SavedViewRepository:
    def __init__(self, db: Session):
        self.db = db

    def list(self) -> list[SavedView]:
        return list(
            self.db.scalars(
                select(SavedView).order_by(SavedView.position, SavedView.updated_at.desc())
            )
        )

    def get(self, view_id: int) -> SavedView | None:
        return self.db.get(SavedView, view_id)

    def upsert(
        self, ticker: str, interval: str, range_from: int, range_to: int, ticker2: str = "", join_date: str = ""
    ) -> SavedView:
        key = {"ticker": ticker, "interval": interval, "ticker2": ticker2, "join_date": join_date}
        view = self.db.scalar(select(SavedView).filter_by(**key))
        if view is None:
            top = self.db.scalar(select(func.min(SavedView.position))) or 0
            view = SavedView(**key, position=top - 1)
        view.range_from = range_from
        view.range_to = range_to
        self.db.add(view)
        self.db.commit()
        self.db.refresh(view)
        return view

    def reorder(self, view_ids: Sequence[int]) -> None:
        views = {v.id: v for v in self.db.scalars(select(SavedView))}
        ordered = [views.pop(i) for i in view_ids if i in views]
        ordered += sorted(views.values(), key=lambda v: v.position)
        for position, view in enumerate(ordered):
            view.position = position
        self.db.commit()

    def defaults(self) -> dict[str, int]:
        return {row.panel: row.view_id for row in self.db.scalars(select(PanelDefault))}

    def set_default(self, panel: str, view_id: int | None) -> None:
        self.db.execute(delete(PanelDefault).where(PanelDefault.panel == panel))
        if view_id is not None:
            self.db.add(PanelDefault(panel=panel, view_id=view_id))
        self.db.commit()

    def delete(self, view: SavedView) -> None:
        # SQLite reuses the highest id, so a default must not outlive its view.
        self.db.execute(delete(PanelDefault).where(PanelDefault.view_id == view.id))
        self.db.delete(view)
        self.db.commit()
