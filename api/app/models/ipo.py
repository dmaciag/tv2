from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import StateBase


class Ipo(StateBase):
    """When a well-known company's shares were first sold to the public."""

    __tablename__ = "ipos"

    ticker: Mapped[str] = mapped_column(String(8), primary_key=True)
    company: Mapped[str] = mapped_column(String(64))
    date: Mapped[str] = mapped_column(String(10))  # YYYY-MM-DD
    precision: Mapped[str] = mapped_column(String(5))  # how much of the date is known: day, month or year
    logo: Mapped[str] = mapped_column(String(32))  # a file in ui/public/history/logos
