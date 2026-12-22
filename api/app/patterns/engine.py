"""Finds "shoes" in ADX: a sharp climb, a rounded top, a drop, a plateau about twice as long as that top,
then a taper. -DI follows ADX from just underneath, and +DI stays far below both.

Every candidate is a first ADX peak, the valley it rose from, and an end bar. A candidate is judged
only on bars up to its end, so `detected_at` is the bar on which it could first have been recognised.
"""

from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np

from app.patterns import dtw
from app.patterns.config import PatternConfig

ONSET_HEIGHT = 0.08  # the ascent starts where ADX last was this close to its valley
BASE_HEIGHT = 0.25  # how far up the climb a drifting base may lie
BASE_WIGGLE = 0.02
CLIMB_FROM = 0.15  # the climb is timed from this height up to the level of the top
BELOW_VALLEY = -0.4
SPENT_HEIGHT = 0.35  # once below this, a rebound belongs to the next move
REBOUND = 0.12
SECONDARY_RISE = 0.08
ENDS_PER_PEAK = 40
DRAWN_SEGMENTS = 40
DRAWN_ASPECT = 2.0  # the pattern is about twice as wide as tall to the eye


@dataclass
class Detection:
    start: int
    end: int
    peak: int
    top_start: int
    top_end: int
    plateau_start: int
    plateau_end: int
    status: str
    scores: dict[str, float]
    features: dict[str, float]
    events: dict[str, int | None]
    crossovers: list[tuple[int, str]]
    secondary: tuple[int, float] | None
    late_crossover: int | None
    reasons: list[str] = field(default_factory=list)
    detected_at: int = 0
    completed_at: int | None = None
    direction: str = "forward"  # "reverse" is the shoe mirrored in time: found on the lines read backwards

    @property
    def overall(self) -> float:
        return self.scores["overall"]


@dataclass
class Ascent:
    """The climb from a valley to a first peak. Fixed by those two, so every end bar shares it."""

    onset: int
    peak: int
    base: float
    prominence: float
    bars: float  # from CLIMB_FROM to the level of the top
    speed: float  # ADX points per bar
    top_start: float
    follow: tuple[int, int, float, float]


def ramp(value: float, zero: float, full: float) -> float:
    """0 at `zero`, 100 at `full`, straight between. `zero` may be the larger of the two."""
    if zero == full:
        return 100.0 if value >= full else 0.0
    return float(min(max((value - zero) / (full - zero), 0.0), 1.0) * 100)


@lru_cache(maxsize=128)
def _smoother(n: int) -> np.ndarray:
    """Penalised least squares that keeps shapes about a fifth of the pattern long and drops finer ones."""
    d2 = np.diff(np.eye(n), n=2, axis=0)
    return np.linalg.inv(np.eye(n) + (n / 30) ** 4 * d2.T @ d2)


def _reversals(h: np.ndarray, size: float) -> int:
    """Changes of direction between moves of at least `size`."""
    count, direction = 0, 0
    low = high = h[0]
    for value in h[1:].tolist():
        if direction >= 0:
            high = max(high, value)
            if high - value >= size:
                count += direction == 1
                direction, low = -1, value
                continue
        if direction <= 0:
            low = min(low, value)
            if value - low >= size:
                count += direction == -1
                direction, high = 1, value
    return count


def _local_highs(x: np.ndarray) -> np.ndarray:
    return np.flatnonzero((x[1:-1] >= x[:-2]) & (x[1:-1] > x[2:])) + 1


def _crossing(h: np.ndarray, i: int, level: float) -> float:
    """Where the line passes `level` between bars i and i + 1."""
    step = h[i + 1] - h[i]
    return i + float((level - h[i]) / step) if step else float(i)


def _efficiency(h: np.ndarray) -> float:
    """Net movement over total movement: 1 when the line never turns back."""
    travelled = np.abs(np.diff(h)).sum()
    return float(abs(h[-1] - h[0]) / travelled) if travelled > 0 else 1.0


class ShoeDetector:
    def __init__(self, config: PatternConfig | None = None, references: list[np.ndarray] | None = None):
        """`references` are extra windows (ADX, +DI, -DI by bar) to compare with, such as accepted patterns."""
        self.config = config or PatternConfig()
        r = self.config.reference
        shapes = [dtw.reference_lines(), *(dtw.shape_of(x) for x in references or [])]
        self.references = [dtw.resample(s, r.points) for s in shapes]
        weights = np.array([r.adx_weight, r.plus_di_weight, r.minus_di_weight])
        self.channel_weights = weights / max(weights.sum(), 1e-9)

    def scan(
        self, adx: np.ndarray, plus_di: np.ndarray, minus_di: np.ndarray, direction: str = "forward"
    ) -> list[Detection]:
        """Every qualifying pattern, in time order. The three lines share an index and have no gaps.

        The "reverse" shoe is the forward one flipped across the vertical axis: a taper, a plateau, a rise,
        a rounded top, then a sharp fall. It is found by reading the lines backwards and mirroring the result.
        """
        if direction == "reverse":
            mirrored = self.scan(adx[::-1], plus_di[::-1], minus_di[::-1])
            return sorted((_mirror(d, len(adx)) for d in mirrored), key=lambda d: d.start)
        lines = np.stack([adx, plus_di, minus_di]).astype(float)
        if lines.shape[1] < self.config.geometry.min_bars:
            return []
        found = []
        for peak in _local_highs(lines[0]):
            best, tries = None, []
            for onset in self._onsets(lines[0], int(peak)):
                detection, ends = self._best_end(lines, int(peak), onset)
                tries += ends
                if detection and (best is None or detection.overall > best.overall):
                    best = detection
            if best:
                found.append((best, sorted(tries, key=lambda t: t[0])))
        kept = self._strongest(found)
        for detection, tries in kept:
            self._date(lines, detection, tries)
        return sorted((d for d, _ in kept), key=lambda d: d.start)

    # Candidates

    def _onsets(self, adx: np.ndarray, peak: int) -> list[int]:
        """Where the climb to the peak may have begun: its deepest valley, its nearest clear one, and the
        last low of a shallow base before the climb proper."""
        g = self.config.geometry
        first = max(0, peak - g.max_bars)
        higher = np.flatnonzero(adx[first:peak] > adx[peak])
        if higher.size:
            first += int(higher[-1]) + 1
        if peak - first < 2:
            return []
        before = adx[first:peak]
        deepest = int(np.argmin(before))
        # The nearest valley that a further rise of a quarter of the climb separates from what came before.
        nearest, low = deepest, adx[peak]
        for i in range(len(before) - 1, -1, -1):
            if before[i] < low:
                low, nearest = before[i], i
            elif before[i] - low > 0.25 * (adx[peak] - low):
                break
        # A base that drifts for months before the climb is not part of it to the eye.
        climb = adx[peak] - before[deepest]
        last_low, low = deepest, adx[peak]
        for i in range(len(before) - 1, deepest, -1):
            if before[i] < low:
                low, last_low = before[i], i
            elif low - before[deepest] <= BASE_HEIGHT * climb and before[i] - low >= BASE_WIGGLE * climb:
                break
        onsets = []
        for valley in sorted({deepest, nearest, last_low}):
            climb = adx[peak] - before[valley]
            if climb < g.min_prominence:
                continue
            near = np.flatnonzero(before[valley:] <= before[valley] + ONSET_HEIGHT * climb)
            onsets.append(first + valley + int(near[-1]))
        return sorted(set(onsets))

    def _ascent(self, lines: np.ndarray, peak: int, onset: int) -> Ascent | None:
        """The climb to the peak, or None if no end could make it part of a pattern."""
        c, adx = self.config, lines[0]
        if adx[peak] <= c.top.min_adx:
            return None
        base = float(adx[onset : peak + 1].min())
        prominence = float(adx[peak]) - base
        h = (adx[onset : peak + 1] - base) / prominence
        # Crossings lie between bars: a climb can be so sharp that whole bars are too coarse to time it.
        left = _crossing(h, int(np.flatnonzero(h < CLIMB_FROM)[-1]), CLIMB_FROM)
        into = _crossing(h, int(np.flatnonzero(h < c.top.level)[-1]), c.top.level)
        bars = max(into - left, 0.5)
        speed = (c.top.level - CLIMB_FROM) * prominence / bars
        if ramp(speed, c.climb.min_speed, c.climb.good_speed) < c.minimums.climb:
            return None
        follow = self._follow(lines, peak, onset, onset + left, bars, prominence)
        if follow is None:
            return None
        return Ascent(onset, peak, base, prominence, bars, speed, onset + into, follow)

    def _plateaus(self, right: np.ndarray, floor: float) -> tuple[np.ndarray, np.ndarray]:
        """For each bar after the peak, the longest plateau finished by then (first, last); last is -1 if none.

        Its average is above `floor`.
        """
        c = self.config
        n = len(right)
        firsts, lasts = np.zeros(n, int), np.full(n, -1)
        sums = np.concatenate([[0.0], np.cumsum(right)])
        # It can't begin until ADX has dropped from the first top; after that it may rise again.
        dropped = np.flatnonzero(right <= 1 - c.top.min_drop)
        begin = int(dropped[0]) if dropped.size else n
        first, best = begin, (0, -1)
        for j in range(begin, n):
            window = right[first : j + 1]
            while window.max() - window.min() > c.plateau.band:
                first += 1
                window = window[1:]
            mean = (sums[j + 1] - sums[first]) / (j + 1 - first)
            if mean >= c.plateau.min_height and mean > floor and j - first > best[1] - best[0]:
                best = (first, j)
            firsts[j], lasts[j] = best
        return firsts, lasts

    def _best_end(self, lines: np.ndarray, peak: int, onset: int):
        """The strongest pattern over every end bar, if any, and the (end, ascent, plateau, completed) worth dating."""
        c, adx = self.config, lines[0]
        ascent = self._ascent(lines, peak, onset)
        if ascent is None:
            return None, []
        right = (adx[peak : onset + c.geometry.max_bars] - ascent.base) / ascent.prominence
        right = right[: self._pattern_limit(right)]
        n = len(right)
        if peak - onset + n < c.geometry.min_bars:
            return None, []

        firsts, lasts = self._plateaus(right, (c.plateau.min_adx - ascent.base) / ascent.prominence)
        at = np.arange(n)
        low = np.flatnonzero(right < c.top.level)
        top_ends = np.minimum(firsts, low[0] if low.size else n)
        lengths = (lasts - firsts + 1) / (peak + top_ends - ascent.top_start)
        possible = (
            (lasts > 0)
            & (at + peak - onset + 1 >= c.geometry.min_bars)
            & (lengths >= c.plateau.min_length)
            & (lengths <= c.plateau.max_length)
        )
        heights = np.array([right[a : b + 1].mean() if b > 0 else 0.0 for a, b in zip(firsts, lasts)])
        completed = right <= heights * (1 - c.geometry.completed_drop)
        at_last_bar = peak + at == len(adx) - 1
        reportable = completed | at_last_bar if c.geometry.developing_at_end_only else np.ones(n, bool)

        def plateau(k: int) -> tuple[int, int]:
            return peak + int(firsts[k]), peak + int(lasts[k])

        ends = [(peak + int(k), ascent, plateau(k), bool(completed[k])) for k in np.flatnonzero(possible)]
        shown = np.flatnonzero(possible & reportable)
        if shown.size == 0:
            return None, ends
        step = max(1, int(np.ceil(shown.size / ENDS_PER_PEAK)))
        tried = np.unique(np.append(shown[::step], shown[-1]))
        best = None
        for k in tried:
            d = self._evaluate(lines, ascent, peak + int(k), plateau(k), bool(completed[k]))
            if d and (best is None or d.overall > best.overall):
                best = d
        return best, ends

    def _pattern_limit(self, right: np.ndarray) -> int:
        """Bars after the peak before something else begins: a new high, a new low, or a rebound once spent."""
        low, low_at = 1.0, 0
        for i, value in enumerate(right.tolist()):
            if value > self.config.plateau.max_height or value < BELOW_VALLEY:
                return i
            if value < low:
                low, low_at = value, i
            elif low < SPENT_HEIGHT and value - low > REBOUND:
                return low_at + 1
        return len(right)

    # Judging one candidate

    def _evaluate(self, lines, ascent: Ascent, end: int, plateau: tuple[int, int], completed: bool):
        """Score one candidate, or None if it fails a requirement. Reads nothing after `end`."""
        c = self.config
        onset, peak = ascent.onset, ascent.peak
        base, prominence = ascent.base, ascent.prominence
        h = (lines[0][onset : end + 1] - base) / prominence
        length = len(h)
        top, first, last = peak - onset, plateau[0] - onset, plateau[1] - onset

        # A sharp climb, both on the chart and next to the rest of the pattern
        climb_share = ascent.bars / length
        climb = min(
            ramp(ascent.speed, c.climb.min_speed, c.climb.good_speed),
            ramp(climb_share, c.climb.max_share, c.climb.good_share),
        )
        if climb < c.minimums.climb:
            return None

        # A rounded top. Carrying on at the climb's speed to the peak and back down would be a spike.
        low = np.flatnonzero(h[top:first] < c.top.level)
        top_end = top + int(low[0]) if low.size else first
        leaves = _crossing(h, top_end - 1, c.top.level) if low.size else float(top_end)
        top_start = ascent.top_start - onset
        top_bars = leaves - top_start
        climb_speed = (c.top.level - CLIMB_FROM) / ascent.bars
        # Judged at the very tip: a wide top can still come to a point.
        tip_start = _crossing(h, int(np.flatnonzero(h[:top] < c.top.tip)[-1]), c.top.tip)
        tip_end = _crossing(h, top + int(np.flatnonzero(h[top:] < c.top.tip)[0]) - 1, c.top.tip)
        tip_bars = tip_end - tip_start
        # 1 is two straight sides at the speed of the climb, however many bars they take.
        roundness = tip_bars / (2 * (1 - c.top.tip) / climb_speed)
        # Judged on its shorter side too, so one that rounds over and then collapses still counts as a spike.
        shorter = min(top - top_start, leaves - top) / ((1 - c.top.level) / climb_speed)
        rounded = min(
            ramp(tip_bars, c.top.spike, c.top.round),
            ramp(roundness, 0.9, 1.4),
            ramp(shorter, 0.3, 1.0),
        )
        if top_bars < c.top.min_bars or rounded < c.minimums.top:
            return None

        # The plateau: level, high enough, and about twice as long as the top
        flat = h[first : last + 1]
        height = float(flat.mean())
        times_top = len(flat) / top_bars
        if not c.plateau.min_length <= times_top <= c.plateau.max_length:
            return None
        x = np.arange(len(flat))
        trend = np.polyfit(x, flat, 1)
        drift = float(trend[0]) * len(flat)
        # A plateau falls far slower than the descent around it; otherwise it is only a part of one long slide.
        decline = -float(trend[0]) / max((1 - float(h[-1])) / (length - 1 - top), 1e-9)
        if decline > c.plateau.max_decline:
            return None
        # About a straight line, so a second hump counts against it as much as a rough line does.
        noise = float(np.std(flat - np.polyval(trend, x)))
        sized = (
            ramp(times_top, c.plateau.min_length * 0.5, c.plateau.good_length)
            if times_top <= c.plateau.good_length
            else ramp(times_top, c.plateau.max_length * 1.25, c.plateau.good_length * 1.25)
        )
        plateau_score = (
            0.35 * sized
            + 0.3 * ramp(abs(drift), c.plateau.max_slope, c.plateau.max_slope * 0.25)
            + 0.15 * ramp(height, c.plateau.min_height * 0.75, c.plateau.good_height)
            + 0.2 * ramp(noise, c.plateau.max_noise, 0.015)
        )
        if plateau_score < c.minimums.plateau:
            return None

        hold, hold_features = self._hold(lines, ascent, end)
        if hold < c.minimums.hold:
            return None

        di = self._directional(lines, ascent, end, onset + top_end, plateau)
        if di is None or di["score"] < c.minimums.di:
            return None

        # The slowest measures, so they come after everything that can reject a candidate more cheaply.
        secondary = self._secondary(h, top_end)
        smoothness, smooth_features = self._smoothness(h, top, secondary, noise)
        if smoothness < c.minimums.smoothness:
            return None

        after = h[last:]
        drop = (height - float(h[-1])) / max(height, 1e-9)
        taper = (
            ramp(_efficiency(after), 0.4, 0.95) if completed else 50 + 0.5 * ramp(drop, 0, c.geometry.completed_drop)
        )

        start = min(onset, di["events"]["minus_di_rise"])
        shape = dtw.resample(dtw.normalise(lines[:, start : end + 1], base, prominence), c.reference.points)
        apart = min(
            dtw.distance(shape, r, self.channel_weights, c.reference.warp, open_end=not completed)
            for r in self.references
        )
        reference = float(100 * np.exp(-((apart / c.reference.tolerance) ** 2)))
        if reference < c.minimums.reference:
            return None

        scores = {
            "climb": climb,
            "top": rounded,
            "hold": hold,
            "plateau": plateau_score,
            "smoothness": smoothness,
            "di": di["score"],
            "taper": taper,
            "reference": reference,
        }
        weights = c.weights.model_dump()
        scores["overall"] = sum(scores[k] * w for k, w in weights.items()) / max(sum(weights.values()), 1e-9)
        if scores["overall"] < c.minimums.overall:
            return None

        above = np.clip(h, 0, None)
        detection = Detection(
            start=start,
            end=end,
            peak=peak,
            top_start=min(int(np.ceil(ascent.top_start)), peak),
            top_end=onset + top_end - 1,
            plateau_start=plateau[0],
            plateau_end=plateau[1],
            status="completed" if completed else "developing",
            scores=scores,
            features={
                "peak_prominence": prominence,
                "peak_adx": base + prominence,
                "plateau_adx": base + prominence * height,
                "baseline": base,
                "climb_bars": ascent.bars,
                "climb_speed": ascent.speed,
                "climb_share": climb_share,
                "top_bars": top_bars,
                "top_roundness": roundness,
                "tip_bars": tip_bars,
                **hold_features,
                "plateau_height": height,
                "plateau_duration": len(flat) / length,
                "plateau_to_top": times_top,
                "plateau_drift": drift,
                "plateau_decline": decline,
                "area_ratio": float(np.trapezoid(above[top:]) / max(np.trapezoid(above[: top + 1]), 1e-9)),
                "taper_drop": drop,
                **smooth_features,
                **di["features"],
                "reference_distance": apart,
            },
            events={"climb_start": onset, "adx_peak": peak, **di["events"]},
            crossovers=di["crossovers"],
            secondary=(onset + secondary[0], secondary[1]) if secondary else None,
            late_crossover=di["late_crossover"],
        )
        detection.reasons = _reasons(detection)
        return detection

    def _smoothness(self, h: np.ndarray, top: int, second: tuple[int, float] | None, noise: float) -> tuple[float, dict[str, float]]:
        """Roughness of the line as it is. The smooth copy is only something to measure it against."""
        s = self.config.smoothness
        n = len(h)
        smooth = _smoother(n) @ h
        step, smooth_step = np.diff(h), np.diff(smooth)
        travelled = np.abs(step).sum()
        needed = (h[top] - h[0]) + (h[top] - h[-1]) + (2 * second[1] if second else 0)
        variation = float(travelled / max(needed, 1e-9) - 1)
        dx = DRAWN_ASPECT / (n - 1)
        path = float(np.hypot(dx, step).sum() / np.hypot(dx, smooth_step).sum() - 1)
        residual = float(np.sqrt(np.mean((h - smooth) ** 2)))
        bending = float(np.sqrt((np.diff(step) ** 2).sum() / max((step**2).sum(), 1e-12)))
        # Turning is summed over a fixed number of segments: summed per bar it would grow with the length
        # of the pattern. Anything finer than a segment is caught by the measures above.
        drawn = h if n <= DRAWN_SEGMENTS else np.interp(np.linspace(0, n - 1, DRAWN_SEGMENTS + 1), np.arange(n), h)
        angles = np.arctan2(np.diff(drawn), DRAWN_ASPECT / (len(drawn) - 1))
        curvature = float(np.abs(np.diff(angles)).sum())
        against = float(np.abs(step[step * smooth_step < 0]).sum() / max(travelled, 1e-9))
        reversals = _reversals(h, s.reversal_size)

        parts = np.array(
            [
                ramp(variation, s.max_variation, 0.05),
                ramp(path, s.max_path, 0.02),
                ramp(residual, s.max_residual, 0.012),
                ramp(bending, s.max_bending, 0.2),
                ramp(curvature, s.max_curvature, 5),
                ramp(reversals, s.max_reversals, 3),
                ramp(against, s.max_against_trend, 0.03),
                ramp(noise, self.config.plateau.max_noise, 0.015),
            ]
        )
        # Half the score is the three worst measures, so good ones can't hide a kind of roughness.
        score = float(0.5 * parts.mean() + 0.5 * np.sort(parts)[:3].mean())
        features = {
            "excess_variation": variation,
            "excess_path": path,
            "residual": residual,
            "bending": bending,
            "curvature": curvature,
            "reversals": reversals,
            "against_trend": against,
            "plateau_noise": noise,
        }
        return score, features

    def _follow(self, lines, peak: int, onset: int, climb_start: float, bars: float, prominence: float):
        """How -DI goes up with the first climb: (where it starts, its high, its rise, its lag in climbs).

        It may lead or follow slightly. None if it does neither, whatever comes after the peak.
        """
        c = self.config.directional
        adx, _, minus_di = lines
        earliest = max(0, onset - max(3, (peak - onset) // 2))
        high = earliest + int(np.argmax(minus_di[earliest : peak + 1]))
        back = max(0, high - (peak - onset))
        rise_at = back + int(np.argmin(minus_di[back : high + 1]))
        rise = float(minus_di[high] - minus_di[rise_at]) / prominence
        if rise < c.min_rise:
            return None
        half = (minus_di[high] + minus_di[rise_at]) / 2
        half_up = rise_at + int(np.argmax(minus_di[rise_at : high + 1] >= half))
        lag = (half_up - (climb_start + bars / 2)) / max(bars, 1)
        if lag > c.max_lag:
            return None
        return rise_at, high, rise, lag

    def _hold(self, lines, ascent: Ascent, end: int) -> tuple[float, dict[str, float]]:
        """How long ADX is up, and how far above -DI it is on average from the peak on."""
        c = self.config.hold
        adx, _, minus_di = lines
        first = ascent.peak
        while first > ascent.onset and adx[first - 1] >= c.adx:
            first -= 1
        after = adx[ascent.peak : end + 1]
        spent = np.flatnonzero(after < ascent.base + SPENT_HEIGHT * ascent.prominence)
        up = np.flatnonzero(after[: int(spent[0])] >= c.adx) if spent.size else np.flatnonzero(after >= c.adx)
        last = ascent.peak + (int(up[-1]) if up.size else 0)
        body = slice(ascent.peak, last + 1)
        gap = float((adx[body] - minus_di[body]).mean())
        bars = last - first + 1
        near = ramp(gap, 0, c.good_gap) if gap <= c.far_gap else ramp(gap, c.max_gap, c.far_gap)
        score = c.gap_weight * near + (1 - c.gap_weight) * ramp(bars, c.min_bars, c.good_bars)
        return float(score), {"bars_up": bars, "gap_above_minus_di": gap}

    def _directional(self, lines, ascent: Ascent, end: int, top_end: int, plateau: tuple[int, int]):
        """The -DI and +DI side of the pattern, or None if +DI is too close. -DI may be jagged."""
        c = self.config.directional
        adx, plus_di, minus_di = lines
        rise_at, high, rise, lag = ascent.follow

        def under(first: int, last: int) -> tuple[float, float]:
            """Average gap from ADX down to -DI, and how well that counts as just underneath."""
            gap = float((adx[first : last + 1] - minus_di[first : last + 1]).mean()) / ascent.prominence
            return gap, ramp(gap, -c.max_above, 0) if gap < 0 else ramp(gap, c.max_gap, c.good_gap)

        top_first = min(int(np.ceil(ascent.top_start)), ascent.peak)
        top_gap, top_under = under(top_first, top_end - 1)
        flat_gap, flat_under = under(*plateau)

        # +DI has to be far below in both places.
        places = [slice(top_first, top_end), slice(plateau[0], plateau[1] + 1)]
        separation = max(float(plus_di[p].mean() / max(minus_di[p].mean(), 1e-9)) for p in places)
        body = slice(top_first, plateau[1] + 1)
        lead = float(np.mean(minus_di[body] > plus_di[body]))
        if separation > c.max_separation or lead < c.min_lead:
            return None

        # Either place will do; both is a little better.
        hugs = 0.85 * max(top_under, flat_under) + 0.15 * min(top_under, flat_under)
        score = (
            0.25 * ramp(rise, c.min_rise * 0.5, c.good_rise)
            + 0.45 * hugs
            + 0.3 * ramp(separation, c.max_separation * 1.1, c.good_separation)
        )

        ahead = plus_di[rise_at : end + 1] > minus_di[rise_at : end + 1]
        flips = np.flatnonzero(ahead[1:] != ahead[:-1]) + 1
        crossovers = [(rise_at + int(i), "plus_above_minus" if ahead[i] else "minus_above_plus") for i in flips]
        late = next((i for i, kind in crossovers if kind == "plus_above_minus" and i > plateau[0]), None)
        return {
            "score": float(score),
            "events": {"minus_di_rise": rise_at, "minus_di_high": high},
            "crossovers": crossovers,
            "late_crossover": late,
            "features": {
                "minus_di_rise": rise,
                "minus_di_lag": lag,
                "minus_di_gap_top": top_gap,
                "minus_di_gap_plateau": flat_gap,
                "minus_di_under_top": top_under,
                "minus_di_under_plateau": flat_under,
                "plus_di_to_minus_di": separation,
            },
        }

    @staticmethod
    def _secondary(h: np.ndarray, top_end: int) -> tuple[int, float] | None:
        """A later ADX peak, after the first top: where it is and how far it rose."""
        after = h[top_end:]
        if len(after) < 3:
            return None
        rises = after - np.minimum.accumulate(after)
        k = int(np.argmax(rises))
        if rises[k] < SECONDARY_RISE or after[k] - after[k:].min() < SECONDARY_RISE / 2:
            return None
        return top_end + k, float(rises[k])

    # Choosing and dating

    def _strongest(self, found: list) -> list:
        kept: list = []
        for item in sorted(found, key=lambda f: f[0].overall, reverse=True):
            d = item[0]
            if all(_overlap(d, k[0]) <= self.config.scan.max_overlap for k in kept):
                kept.append(item)
        return kept

    def _date(self, lines, detection: Detection, tries: list) -> None:
        """The first bars on which this same peak qualified at all, and qualified as completed."""
        detection.detected_at = detection.end
        detection.completed_at = detection.end if detection.status == "completed" else None
        seen = False
        for end, ascent, plateau, completed in tries:
            if end >= detection.end:
                break
            if seen and not completed:
                continue
            if self._evaluate(lines, ascent, end, plateau, completed):
                if not seen:
                    detection.detected_at = end
                    seen = True
                if completed:
                    detection.completed_at = end
                    break


def _mirror(d: Detection, n: int) -> Detection:
    """A detection made on the lines read backwards, placed on the bars as they run."""

    def at(i: int) -> int:
        return n - 1 - i

    def maybe(i: int | None) -> int | None:
        return None if i is None else at(i)

    end = at(d.start)
    return Detection(
        start=at(d.end),
        end=end,
        peak=at(d.peak),
        top_start=at(d.top_end),
        top_end=at(d.top_start),
        plateau_start=at(d.plateau_end),
        plateau_end=at(d.plateau_start),
        # Whether a mirrored shoe has finished can't be told from bars read backwards: it has all of its bars.
        status="completed",
        scores=d.scores,
        features=d.features,
        events={name: maybe(i) for name, i in d.events.items()},
        crossovers=sorted((at(i), kind) for i, kind in d.crossovers),
        secondary=(at(d.secondary[0]), d.secondary[1]) if d.secondary else None,
        late_crossover=maybe(d.late_crossover),
        reasons=[*d.reasons[:-1], "Mirrored: the same shoe read backwards in time"],
        detected_at=end,
        completed_at=end,
        direction="reverse",
    )


def _overlap(a: Detection, b: Detection) -> float:
    """Shared bars as a part of the shorter pattern, so one inside another counts in full."""
    shared = min(a.end, b.end) - max(a.start, b.start) + 1
    return max(shared, 0) / (min(a.end - a.start, b.end - b.start) + 1)


def _reasons(d: Detection) -> list[str]:
    f = d.features
    lines = [
        f"ADX climbed {f['peak_prominence']:.0f} points to {f['peak_adx']:.0f}, at {f['climb_speed']:.1f} points a bar",
        f"Rounded top of {f['top_bars']:.0f} bars, its tip {f['tip_bars']:.0f} bars",
        f"ADX stays up for {f['bars_up']:.0f} bars, on average {f['gap_above_minus_di']:.0f} points above −DI",
        f"Plateau {f['plateau_to_top']:.1f}× as long as the top, averaging ADX {f['plateau_adx']:.0f}",
    ]
    places = [place for place in ("top", "plateau") if f[f"minus_di_under_{place}"] >= 60]
    lines.append(
        f"−DI sits just under ADX on the {' and the '.join(places)}" if places else "−DI is not right under ADX"
    )
    lines.append(f"+DI averages {f['plus_di_to_minus_di']:.0%} of −DI")
    if d.secondary:
        lines.append("ADX rises again after the first top")
    lines.append(
        f"ADX tapered {f['taper_drop']:.0%} below the plateau"
        if d.status == "completed"
        else "Still developing: ADX has not tapered off the plateau yet"
    )
    return lines
