import numpy as np
import pandas as pd

from app.models.pattern import PatternExample
from app.patterns import Detection, PatternConfig, ShoeDetector
from app.patterns.ratios import LINES, shoe_lines
from app.repositories.pattern_repository import PatternRepository
from app.schemas.pattern import (
    Crossover,
    PatternDetection,
    PatternExampleCreate,
    PatternLines,
    PatternScan,
    PatternScores,
    PatternSettingField,
    SecondaryPeak,
)
from app.schemas.symbol import Candle

SAME_PATTERN_OVERLAP = 0.7
MAX_REFERENCES = 30  # the most recently accepted patterns compared with


class ExampleNotFoundError(Exception):
    pass


class PatternService:
    def __init__(self, repository: PatternRepository):
        self.repository = repository

    # Settings

    def get_config(self) -> PatternConfig:
        return _with_overrides(self.repository.get_overrides())

    def set_config(self, config: PatternConfig) -> PatternConfig:
        """Only what differs from the defaults is stored, so improved defaults still reach the rest."""
        defaults = PatternConfig().model_dump()
        overrides = {
            group: changed
            for group, values in config.model_dump().items()
            if (changed := {k: v for k, v in values.items() if v != defaults[group][k]})
        }
        self.repository.set_overrides(overrides)
        return config

    @staticmethod
    def setting_fields() -> list[PatternSettingField]:
        fields = []
        for group, info in PatternConfig.model_fields.items():
            for key, spec in info.annotation.model_json_schema()["properties"].items():
                fields.append(
                    PatternSettingField(
                        group=group,
                        key=key,
                        description=spec.get("description", key),
                        type=spec["type"],
                        default=spec["default"],
                        minimum=spec.get("minimum", spec.get("exclusiveMinimum")),
                        maximum=spec.get("maximum"),
                    )
                )
        return fields

    # Scanning

    def references(self) -> list[np.ndarray]:
        """Accepted patterns to compare with besides the built-in one."""
        if not self.get_config().reference.use_accepted:
            return []
        accepted = self.repository.examples(accepted=True)[-MAX_REFERENCES:]
        return [np.array([e.lines[key] for key in LINES]) for e in accepted]

    def scan(self, symbol: str, timeframe: str, candles: list[Candle], direction: str = "forward") -> PatternScan:
        bars = pd.DataFrame([c.model_dump() for c in candles]).set_index("time")
        table = shoe_lines(bars)
        detections = ShoeDetector(self.get_config(), self.references()).scan(
            *(table[key].to_numpy() for key in LINES), direction=direction
        )

        judged = self.repository.examples(symbol, timeframe)
        patterns = [_to_schema(symbol, timeframe, table, d) for d in detections]
        for pattern in patterns:
            example = next((e for e in judged if _same_pattern(e, pattern)), None)
            if example:
                pattern.example_id = example.id
                pattern.label = _label(example)
        return PatternScan(symbol=symbol, timeframe=timeframe, patterns=patterns)

    # Accepted and rejected examples

    def list_examples(self) -> list[dict]:
        return [_example(e) for e in self.repository.examples()]

    def add_example(self, data: PatternExampleCreate) -> dict:
        p = data.pattern
        # A verdict given before the settings or bars moved the peak a little is replaced, not doubled.
        for old in self.repository.examples(p.symbol, p.timeframe):
            if old.peak_time != p.primary_peak and _same_pattern(old, p):
                self.repository.delete_example(old.id)
        saved = self.repository.save_example(
            PatternExample(
                symbol=p.symbol,
                timeframe=p.timeframe,
                start_time=p.start,
                end_time=p.end,
                peak_time=p.primary_peak,
                accepted=int(data.label == "accepted"),
                overall=p.scores.overall,
                scores=p.scores.model_dump(),
                features=p.features,
                lines=p.lines.model_dump(),
            )
        )
        return _example(saved)

    def delete_example(self, example_id: int) -> None:
        if not self.repository.delete_example(example_id):
            raise ExampleNotFoundError(example_id)


def _with_overrides(overrides: dict) -> PatternConfig:
    """Stored settings over the defaults, leaving out any that no longer exist."""
    values = PatternConfig().model_dump()
    for group, changed in overrides.items():
        for key, value in changed.items():
            if key in values.get(group, {}):
                values[group][key] = value
    return PatternConfig.model_validate(values)


def _label(example: PatternExample) -> str:
    return "accepted" if example.accepted else "rejected"


def _example(example: PatternExample) -> dict:
    columns = {c.name: getattr(example, c.name) for c in example.__table__.columns}
    return {**columns, "label": _label(example)}


def _same_pattern(example: PatternExample, pattern: PatternDetection) -> bool:
    if example.peak_time == pattern.primary_peak:
        return True
    shared = min(example.end_time, pattern.end) - max(example.start_time, pattern.start)
    together = max(example.end_time, pattern.end) - min(example.start_time, pattern.start)
    return shared / max(together, 1) >= SAME_PATTERN_OVERLAP


def _to_schema(symbol: str, timeframe: str, table: pd.DataFrame, d: Detection) -> PatternDetection:
    times = [int(t) for t in table.index]
    inside = table.iloc[d.start : d.end + 1]

    def at(i: int | None) -> int | None:
        return None if i is None else times[i]

    return PatternDetection(
        symbol=symbol,
        timeframe=timeframe,
        direction=d.direction,
        start=times[d.start],
        end=times[d.end],
        low=float(inside.min().min()),
        high=float(inside.max().max()),
        status=d.status,
        detected_at=times[d.detected_at],
        completed_at=at(d.completed_at),
        scores=PatternScores(**d.scores),
        primary_peak=times[d.peak],
        top_start=times[d.top_start],
        top_end=times[d.top_end],
        plateau_start=times[d.plateau_start],
        plateau_end=times[d.plateau_end],
        plateau_height=d.features["plateau_height"],
        plateau_duration=d.features["plateau_duration"],
        plateau_to_top=d.features["plateau_to_top"],
        area_ratio=d.features["area_ratio"],
        crossovers=[Crossover(time=times[i], kind=kind) for i, kind in d.crossovers],
        late_crossover=at(d.late_crossover),
        secondary_peak=SecondaryPeak(
            time=times[d.secondary[0]], value=float(table["adx"].iloc[d.secondary[0]]), rise=d.secondary[1]
        )
        if d.secondary
        else None,
        events={name: at(i) for name, i in d.events.items()},
        features=d.features,
        reasons=d.reasons,
        lines=PatternLines(time=times[d.start : d.end + 1], **{key: inside[key].tolist() for key in LINES}),
    )
