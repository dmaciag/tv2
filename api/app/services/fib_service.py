from app.repositories.fib_repository import FibRepository

DEFAULT_LEVELS = [
    (0, "#787b86"),
    (0.236, "#f23645"),
    (0.382, "#ff9800"),
    (0.5, "#4caf50"),
    (0.618, "#089981"),
    (0.786, "#00bcd4"),
    (1, "#787b86"),
    (1.272, "#e91e63"),
    (1.414, "#f06292"),
    (1.618, "#2962ff"),
    (2, "#9c27b0"),
    (2.618, "#ff5722"),
    (3.618, "#64b5f6"),
    (4.236, "#ffd54f"),
]


class FibService:
    def __init__(self, repository: FibRepository):
        self.repository = repository

    def get_levels(self) -> list[tuple[float, str]]:
        """The defaults until levels are saved, and again if they are all removed."""
        return [(row.level, row.color) for row in self.repository.all()] or DEFAULT_LEVELS

    def set_levels(self, levels: list[tuple[float, str]]) -> list[tuple[float, str]]:
        self.repository.replace(levels)
        return self.get_levels()
