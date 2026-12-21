# Shape rules

Every box on a labeled chart has a shape name. The rules are in `shapes.py`.

## How a shape is read

1. Take the line inside the box: price (log scale), the blue MACD line, or the white ADX line.
2. Smooth it a little, so single bars do not count.
3. Write down its big swings in order: **D** for down, **U** for up.
4. That string is the shape. Size and timeframe do not matter.

A swing counts when the line turns back by at least:

| Panel | Size of a swing |
| --- | --- |
| Price | 30% of the box's height |
| MACD | 25% of the box's height |
| ADX | 12 ADX points |

A box shorter than 6 bars is not named.

## Names

| Swings | Looks like | Price | MACD | ADX |
| --- | --- | --- | --- | --- |
| D | `\` | slide | cliff | fade |
| U | `/` | climb | ramp | build |
| UD | `/\` | mountain | hill | hump |
| DU | `\/` | cup | bowl | valley |
| DUD | `\/\` | two-step drop | failed bounce | valley + fade |
| UDU | `/\/` | mountain + bounce | hill + hook | hump + rebuild |
| UDUD | `/\/\` | twin mountains | twin hills | twin humps |
| DUDU | `\/\/` | double bottom | W bottom | double valley |
| longer | | stair-step | rolling waves | pulses |

## The second word

| Panel | Added to the name | Rule |
| --- | --- | --- |
| Price, ends falling | into a base | The last quarter of the fall covers under 12% of it |
| Price, ends falling | straight fall | One straight line from the top explains 90% or more (R²) |
| Price, ends falling | stepped fall | Any other fall |
| Price, climb | blow-off | Most of the rise is in the last third |
| Price, climb | rolling over | Under 12% of the rise is in the last third |
| MACD | below zero / above zero | 75% or more of the box is on that side, else "through zero" |
| ADX | sellers take over | +DI leads at the start of the box and -DI at the end |
| ADX | buyers take over | The other way round |
| ADX | sellers lead / buyers lead / contested | No change of hands: who leads 60% of the time |

## The yellow box

The yellow boxes marked so far (22 charts; one has no MACD) read like this (`yellow_box_fits` checks it):

| Panel | Swings | In words |
| --- | --- | --- |
| Price | `D` or `UD` | A slide, or a mountain and then the fall |
| MACD | starts with `D` | Falls first: cliff, bowl, failed bounce, W bottom or rolling waves |
| ADX and DI | any | Sellers take over, or sellers lead |

## What this does not show

The thresholds were chosen while looking at these same charts, so agreeing with them proves nothing about new charts.
A matching shape is not a buy signal: see "How good it is" in `README.md`.

The head and shoulders on the two TSLA/CHGG charts and the ADX `shoe` are marked by hand. These rules do not detect them.
