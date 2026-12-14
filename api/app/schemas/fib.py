from pydantic import BaseModel, Field, field_validator


class FibLevel(BaseModel):
    level: float = Field(..., allow_inf_nan=False, description="Ratio: 0 is the bottom, 1 the top")
    color: str = Field(..., pattern=r"^#[0-9a-fA-F]{6}$", description="Colour of its line")


class FibLevels(BaseModel):
    levels: list[FibLevel] = Field(..., max_length=100)

    @field_validator("levels")
    @classmethod
    def clean(cls, levels: list[FibLevel]) -> list[FibLevel]:
        # One line per ratio; the last one given wins.
        return sorted({item.level: item for item in levels}.values(), key=lambda item: item.level)
