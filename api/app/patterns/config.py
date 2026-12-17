"""Everything that can be tuned about shoe detection. Edited from the chart or PUT /api/patterns/config.

Heights are shares of the first ADX top's climb (0 = the valley it rose from, 1 = the peak).
Scores are 0 to 100.
"""

from pydantic import BaseModel, ConfigDict, Field


class Group(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Minimums(Group):
    overall: float = Field(65, ge=0, le=100, description="Overall similarity a pattern needs")
    climb: float = Field(26, ge=0, le=100, description="Sharp first climb")
    top: float = Field(28, ge=0, le=100, description="Rounded first top")
    plateau: float = Field(50, ge=0, le=100, description="Plateau quality")
    hold: float = Field(58, ge=0, le=100, description="ADX stays up for long, a little above -DI")
    smoothness: float = Field(45, ge=0, le=100, description="ADX smoothness")
    di: float = Field(55, ge=0, le=100, description="-DI under ADX, +DI far below")
    reference: float = Field(25, ge=0, le=100, description="Similarity to the reference shape (DTW)")


class Weights(Group):
    climb: float = Field(0.12, ge=0, description="Sharp first climb")
    top: float = Field(0.14, ge=0, description="Rounded first top")
    hold: float = Field(0.2, ge=0, description="ADX stays up for long, a little above -DI")
    plateau: float = Field(0.2, ge=0, description="Plateau quality")
    smoothness: float = Field(0.1, ge=0, description="ADX smoothness")
    di: float = Field(0.14, ge=0, description="-DI under ADX, +DI far below")
    taper: float = Field(0.05, ge=0, description="Taper off the plateau")
    reference: float = Field(0.05, ge=0, description="Similarity to the reference shape (DTW)")


class Geometry(Group):
    min_bars: int = Field(24, ge=10, le=1000, description="Shortest pattern, in bars")
    max_bars: int = Field(260, ge=20, le=600, description="Longest pattern, in bars")
    min_prominence: float = Field(12, ge=0, le=100, description="ADX points the first climb must gain")
    completed_drop: float = Field(0.25, ge=0, le=1, description="Fall from plateau height that completes the pattern")
    developing_at_end_only: bool = Field(True, description="Report untapered patterns only when they reach the last bar")


class Climb(Group):
    min_speed: float = Field(0.8, ge=0, description="ADX points per bar at which the climb scores 0")
    good_speed: float = Field(2.2, ge=0, description="ADX points per bar that score 100")
    max_share: float = Field(0.35, gt=0, le=1, description="Climb as a share of the pattern's bars that scores 0")
    good_share: float = Field(0.14, ge=0, le=1, description="Climb as a share of the pattern's bars that scores 100")


class Top(Group):
    min_adx: float = Field(65, ge=0, le=100, description="ADX must go above this at the first top")
    level: float = Field(0.8, gt=0, lt=1, description="The first top is the part of the line above this height")
    min_bars: int = Field(4, ge=1, le=200, description="Shortest first top, in bars")
    tip: float = Field(0.95, gt=0, lt=1, description="Roundness is judged on the part of the top above this height")
    spike: float = Field(2.5, ge=0, description="Length of the tip that scores 0, in bars")
    round: float = Field(7, ge=0, description="Length of the tip that scores 100, in bars")
    min_drop: float = Field(0.1, ge=0, le=1, description="Fall from the first top before the plateau can begin")


class Plateau(Group):
    min_adx: float = Field(45, ge=0, le=100, description="Average ADX along the plateau must be above this")
    band: float = Field(0.2, gt=0, le=1, description="Height range the plateau must stay inside")
    min_height: float = Field(0.45, ge=0, le=1, description="Lowest average height; below it there is no plateau")
    good_height: float = Field(0.65, ge=0, le=1, description="Average height that scores 100")
    max_height: float = Field(1.1, ge=1, le=2, description="How high ADX may go after the first top")
    min_length: float = Field(1.2, ge=0, description="Shortest plateau, in lengths of the first top")
    good_length: float = Field(2.0, ge=0, description="Ideal plateau, in lengths of the first top")
    max_length: float = Field(4.5, ge=0, description="Longest plateau, in lengths of the first top")
    max_slope: float = Field(0.3, gt=0, description="Height gained or lost along the plateau that scores 0")
    max_decline: float = Field(
        0.37, ge=0, description="How fast the plateau may fall, as a share of the whole descent's speed from the first top"
    )
    max_noise: float = Field(0.07, gt=0, description="Spread about a straight line that scores 0")


class Hold(Group):
    """How long ADX stays up and how far above -DI. Plenty of one makes up for a little less of the other."""

    adx: float = Field(45, ge=0, le=100, description="ADX counts as up at or above this")
    min_bars: int = Field(30, ge=0, le=1000, description="Bars from first up to last up that score 0")
    good_bars: int = Field(60, ge=1, le=1000, description="Bars from first up to last up that score 100")
    good_gap: float = Field(9, ge=0, le=100, description="Average points above -DI, from the peak on, that score 100")
    far_gap: float = Field(13, ge=0, le=100, description="Average points above -DI beyond which the score falls again")
    max_gap: float = Field(24, ge=0, le=100, description="Average points above -DI so far away that they score 0")
    gap_weight: float = Field(0.67, ge=0, le=1, description="How much the gap counts; the length counts for the rest")


class Smoothness(Group):
    """Of ADX only. Each is the value that scores 0; the matching ideal is at or near zero roughness."""

    max_variation: float = Field(0.6, gt=0, description="Total variation beyond the rises and falls themselves")
    max_path: float = Field(0.25, gt=0, description="Drawn line length beyond its smooth approximation")
    max_residual: float = Field(0.07, gt=0, description="RMS distance from the smooth approximation")
    max_bending: float = Field(0.75, gt=0, description="Second derivative energy relative to the first")
    max_curvature: float = Field(16, gt=0, description="Total turning of the drawn line, in radians")
    max_reversals: int = Field(8, ge=2, description="Meaningful changes of direction, the peak included")
    reversal_size: float = Field(0.05, gt=0, le=1, description="Height a move needs to count as a change of direction")
    max_against_trend: float = Field(0.3, gt=0, le=1, description="Share of movement against the smooth trend")


class Directional(Group):
    min_rise: float = Field(0.2, ge=0, description="Rise of -DI with the first climb, in climbs of ADX")
    good_rise: float = Field(0.6, ge=0, description="Rise of -DI that scores 100")
    max_lag: float = Field(0.5, ge=0, description="How late -DI may be half way up, in lengths of the ADX climb")
    good_gap: float = Field(0.25, ge=0, description="Average gap from ADX down to -DI that scores 100")
    max_gap: float = Field(0.8, ge=0, description="Average gap from ADX down to -DI that scores 0")
    max_above: float = Field(0.2, gt=0, description="Average height of -DI above ADX that scores 0")
    good_separation: float = Field(0.35, ge=0, le=1, description="+DI as a share of -DI that scores 100")
    min_lead: float = Field(0.9, ge=0, le=1, description="Share of bars from the top to the plateau's end with -DI above +DI")
    max_separation: float = Field(0.7, ge=0, le=1, description="+DI as a share of -DI above which a pattern is refused")


class Reference(Group):
    points: int = Field(48, ge=16, le=128, description="Points each pattern is resampled to")
    warp: float = Field(0.15, ge=0, le=0.5, description="How far time may be stretched, as a share of the pattern")
    tolerance: float = Field(0.35, gt=0, description="Average distance at which similarity falls to 37")
    adx_weight: float = Field(0.62, ge=0, description="Weight of ADX in the distance")
    minus_di_weight: float = Field(0.26, ge=0, description="Weight of -DI in the distance")
    plus_di_weight: float = Field(0.12, ge=0, description="Weight of +DI in the distance")
    use_accepted: bool = Field(True, description="Also compare with the patterns you accepted")


class Scan(Group):
    max_overlap: float = Field(0.35, ge=0, le=1, description="Overlap above which only the stronger pattern is kept")


class PatternConfig(Group):
    minimums: Minimums = Minimums()
    weights: Weights = Weights()
    geometry: Geometry = Geometry()
    climb: Climb = Climb()
    top: Top = Top()
    plateau: Plateau = Plateau()
    hold: Hold = Hold()
    smoothness: Smoothness = Smoothness()
    directional: Directional = Directional()
    reference: Reference = Reference()
    scan: Scan = Scan()
