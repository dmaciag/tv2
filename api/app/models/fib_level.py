from sqlalchemy import Float, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import StateBase


class FibLevel(StateBase):
    __tablename__ = "fib_levels"

    level: Mapped[float] = mapped_column(Float, primary_key=True)
    color: Mapped[str] = mapped_column(String(7), server_default=text("'#787b86'"))
