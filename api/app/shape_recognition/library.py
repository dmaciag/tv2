"""The shapes in ui/src/shape_images: one folder each, with its screenshots, rules.md and shape.json.

shape.json names the child shapes of each panel and gives the ranges of real charts the screenshots show, with
the dates where one child shape ends and the next begins, so a shape and its children can be measured from prices.
Each example is at its denoised timeframe, and may name a granular one too; "historical" says whether its range is
the start of its chart, before the boom (the default), or the whole chart, today.
"""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[3] / "ui" / "src" / "shape_images"
GLOBAL_RULES = FOLDER / "global_rules.json"  # explained in GLOBAL_RULES.md beside it
PANELS = ("price", "macd")


@dataclass(frozen=True)
class Rules:
    """The time range, timeframe and likeness rules every shape is held to. See GLOBAL_RULES.md."""

    first_bottom: int = 64  # the bottom before the boom is looked for from this bar on
    turn_share: float = 0.05  # bars of the turn up kept after the bottom, as a share of the bars before it
    min_turn: int = 3  # and at least this many
    bar_factor: float = 1.6  # a timeframe is compared if its range has within this factor of the example's bars
    rough_power: float = 0.6  # how much the likeness in roughness counts


def _flat(data: dict) -> dict:
    span, tf, score = data.get("range", {}), data.get("timeframe", {}), data.get("score", {})
    keys = {
        "first_bottom": span.get("first_bottom"), "turn_share": span.get("turn_share"), "min_turn": span.get("min_turn"),
        "bar_factor": tf.get("bar_factor"), "rough_power": score.get("rough_power"),
    }  # fmt: skip
    return {k: v for k, v in keys.items() if v is not None}


def global_rules() -> dict:
    return _flat(json.loads(GLOBAL_RULES.read_text())) if GLOBAL_RULES.exists() else {}


@dataclass(frozen=True)
class Example:
    ratio: str
    timeframe: str
    start: str  # dates, as YYYY-MM-DD
    end: str
    splits: dict[str, tuple[str, ...]] = field(default_factory=dict)  # panel: where each child after the first begins
    granular: str | None = None  # a lower timeframe it is also kept at
    historical: bool = True  # its range is the start of its chart, before the boom; else the whole chart


@dataclass(frozen=True)
class ShapeDefinition:
    id: str
    name: str
    macd_below_zero: bool
    children: dict[str, tuple[str, ...]]  # panel: names of its child shapes, in order
    examples: tuple[Example, ...]
    rules: Rules = field(default_factory=lambda: Rules())


def _name(folder: Path) -> str:
    rules = folder / "rules.md"
    found = rules.exists() and re.search(r"^#\s+(.+)$", rules.read_text(), re.M)
    return found.group(1).strip() if found else folder.name.replace("-", " ").replace("_", " ")


def shapes() -> list[ShapeDefinition]:
    """Every shape with at least one example to measure, in folder order."""
    found = []
    for folder in sorted(p for p in FOLDER.iterdir() if p.is_dir()) if FOLDER.exists() else []:
        spec = folder / "shape.json"
        if not spec.exists():
            continue
        data = json.loads(spec.read_text())
        children = {p: tuple(data.get("children", {}).get(p, ())) for p in PANELS}
        examples = tuple(
            Example(
                e["ratio"], e["timeframe"], e["from"], e["to"],
                {p: tuple(e.get("splits", {}).get(p, ())) for p in PANELS},
                e.get("granular"), bool(e.get("historical", True)),
            )
            for e in data.get("examples", [])
        )  # fmt: skip
        if examples:
            rules = Rules(**{**global_rules(), **_flat(data.get("rules", {}))})
            found.append(ShapeDefinition(folder.name, _name(folder), bool(data.get("macd_below_zero")), children, examples, rules))
    return found
