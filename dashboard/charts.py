"""Altair charts of the dashboard.

One visual language for every chart (colours defined in ui.py):
- severity levels 0-3 use one blue ramp, light to dark, so "more severe" always reads as "darker";
- the calm baseline is grey: a dashed rule in the bar charts, grey bars beside the blue ones;
- a result based on fewer events than the chosen minimum is drawn faded and marked in the tooltip;
- whiskers on a share are the 95 % interval, so a level with few events visibly says "uncertain";
- every chart has a tooltip with the counts, and a table view next to it (st.dataframe in the views).
Median and 90th percentile use blue #257de0 and orange #f47230, validated as a pair for colour-vision
deficiency; orange is below 3:1 on white, so it always comes with a legend and a table view.
"""
import altair as alt
import pandas as pd

from classify import LEVEL_LABELS
from ui import CALM_COLOUR, LEVEL_COLOURS

BLUE = "#257de0"
ORANGE = "#f47230"
INK = "#191919"
SECONDARY_INK = "#666666"
GRID = "#e7e7e7"
AXIS = "#c2c2c2"
LEVEL_NAMES = [f"{level} {LEVEL_LABELS[level]}" for level in LEVEL_COLOURS]
LEVEL_SCALE = alt.Scale(domain=LEVEL_NAMES, range=list(LEVEL_COLOURS.values()))


def _style(chart: alt.Chart, height: int) -> alt.Chart:
    """Transparent background (the card is white), hairline grid, no chart border, quiet axes."""
    return (chart.properties(height=height, background="transparent")
                 .configure_view(stroke=None)
                 .configure_axis(gridColor=GRID, domainColor=AXIS, tickColor=AXIS, labelColor=SECONDARY_INK,
                                 titleColor=SECONDARY_INK, labelFontSize=12, titleFontSize=12, titleFontWeight=600)
                 .configure_axisX(grid=False)
                 .configure_legend(labelColor=SECONDARY_INK, titleColor=SECONDARY_INK, labelFontSize=12)
                 .configure_text(color=SECONDARY_INK))


def level_chart(frame: pd.DataFrame, value: str, low: str | None, high: str | None, n: str,
                baseline: float | None, min_n: int, y_title: str) -> alt.Chart:
    """Bars per severity level coloured by level; the calm baseline as a dashed grey rule."""
    data = frame.assign(enough=frame[n] >= min_n,
                        note=frame[n].map(lambda v: "" if v >= min_n else f"fewer than {min_n} trains measured"))
    tooltip = [alt.Tooltip("level:N", title="Severity"),
               alt.Tooltip(f"{value}:Q", title=y_title, format=".1f"),
               alt.Tooltip(f"{n}:Q", title="Events measured", format=",.0f"),
               alt.Tooltip("note:N", title="Note")]
    if low:
        tooltip.insert(2, alt.Tooltip(f"{low}:Q", title="95 % interval from", format=".1f"))
        tooltip.insert(3, alt.Tooltip(f"{high}:Q", title="95 % interval to", format=".1f"))
    x = alt.X("level:N", sort=LEVEL_NAMES, title=None, axis=alt.Axis(labelAngle=0, labelPadding=6))
    bars = alt.Chart(data).mark_bar(cornerRadiusTopLeft=6, cornerRadiusTopRight=6, size=38).encode(
        x=x,
        y=alt.Y(f"{value}:Q", title=y_title, scale=alt.Scale(zero=True)),
        color=alt.Color("level:N", scale=LEVEL_SCALE, legend=None),
        opacity=alt.condition("datum.enough", alt.value(1.0), alt.value(0.3)),
        tooltip=tooltip,
    )
    layers = [bars]
    if low:
        layers.append(alt.Chart(data).mark_rule(color=INK, strokeWidth=1.5, opacity=0.7).encode(
            x=x, y=f"{low}:Q", y2=f"{high}:Q", tooltip=tooltip))
    if baseline is not None and pd.notna(baseline):
        rule = pd.DataFrame({"baseline": [baseline], "label": [f"calm {baseline:.1f}"]})
        layers.append(alt.Chart(rule).mark_rule(color=CALM_COLOUR, strokeDash=[6, 4], strokeWidth=2).encode(
            y="baseline:Q", tooltip=[alt.Tooltip("baseline:Q", title="Calm baseline", format=".1f")]))
        # Label at the left end of the rule, before the first bar, so no bar covers it.
        layers.append(alt.Chart(rule).mark_text(align="left", baseline="bottom", dx=2, dy=-4, fontWeight=600).encode(
            y="baseline:Q", x=alt.value(0), text="label:N"))
    return _style(alt.layer(*layers), 260)


def share_donut(frame: pd.DataFrame, total_label: str) -> alt.Chart:
    """How the stop events of the selection split over the severity levels: severe weather is rare."""
    data = frame[["level", "stop_events"]].copy()
    total = data["stop_events"].sum()
    data["share"] = data["stop_events"] / total * 100 if total else 0
    base = alt.Chart(data).encode(
        theta=alt.Theta("stop_events:Q", stack=True),
        color=alt.Color("level:N", scale=LEVEL_SCALE, legend=None),
        order=alt.Order("level:N", sort="ascending"),
        tooltip=[alt.Tooltip("level:N", title="Severity"),
                 alt.Tooltip("stop_events:Q", title="Stop events", format=",.0f"),
                 alt.Tooltip("share:Q", title="Share (%)", format=".1f")],
    )
    ring = base.mark_arc(innerRadius=62, outerRadius=92, stroke="#ffffff", strokeWidth=2, cornerRadius=3)
    centre = pd.DataFrame({"line": [f"{int(total):,}", total_label], "dy": [-6, 14], "size": [22, 12]})
    numbers = alt.Chart(centre.iloc[[0]]).mark_text(fontSize=22, fontWeight=700, color=INK, dy=-6).encode(text="line:N")
    label = alt.Chart(centre.iloc[[1]]).mark_text(fontSize=12, color=SECONDARY_INK, dy=14).encode(text="line:N")
    return _style(alt.layer(ring, numbers, label), 210)


def delay_chart(frame: pd.DataFrame, median: str, p90: str, n: str, min_n: int) -> alt.Chart:
    """Median and 90th percentile per level (calm first), joined by a line: the spread of delays."""
    data = frame.assign(enough=frame[n] >= min_n)
    order = data["level"].tolist()
    long = data.melt(id_vars=["level", n, "enough"], value_vars=[median, p90], var_name="measure", value_name="minutes")
    long["measure"] = long["measure"].map({median: "median", p90: "90th percentile"})
    x = alt.X("level:N", sort=order, title=None, axis=alt.Axis(labelAngle=0, labelPadding=6))
    tooltip = [alt.Tooltip("level:N", title="Severity"), alt.Tooltip("measure:N", title="Measure"),
               alt.Tooltip("minutes:Q", title="Delay (min)", format=".1f"),
               alt.Tooltip(f"{n}:Q", title="Events measured", format=",.0f")]
    spread = alt.Chart(data).mark_rule(color=AXIS, strokeWidth=3).encode(x=x, y=f"{median}:Q", y2=f"{p90}:Q")
    points = alt.Chart(long).mark_point(filled=True, size=120, stroke="white", strokeWidth=2).encode(
        x=x,
        y=alt.Y("minutes:Q", title="Delay in minutes"),
        color=alt.Color("measure:N", scale=alt.Scale(domain=["median", "90th percentile"], range=[BLUE, ORANGE]),
                        legend=alt.Legend(title=None, orient="top")),
        opacity=alt.condition("datum.enough", alt.value(1.0), alt.value(0.3)),
        tooltip=tooltip,
    )
    return _style(alt.layer(spread, points), 250)


def compare_chart(frame: pd.DataFrame, category: str, order: list[str], weather_label: str, min_n: int) -> alt.Chart:
    """Grouped bars: share late in the selected weather (blue) and in calm weather (grey), per category."""
    rows = []
    for _, row in frame.iterrows():
        for side, label in (("weather_", weather_label), ("calm_", "calm")):
            rows.append({category: row[category], "condition": label, "late_pct": row[side + "late_pct"],
                         "n": row[side + "n"], "low": row[side + "late_low"], "high": row[side + "late_high"],
                         "enough": row[side + "n"] >= min_n})
    data = pd.DataFrame(rows)
    x = alt.X(f"{category}:N", sort=order, title=None, axis=alt.Axis(labelAngle=0, labelLimit=140, labelPadding=6))
    tooltip = [alt.Tooltip(f"{category}:N", title=" "), alt.Tooltip("condition:N", title="Weather"),
               alt.Tooltip("late_pct:Q", title="Late (%)", format=".1f"),
               alt.Tooltip("low:Q", title="95 % interval from", format=".1f"),
               alt.Tooltip("high:Q", title="95 % interval to", format=".1f"),
               alt.Tooltip("n:Q", title="Events measured", format=",.0f")]
    bars = alt.Chart(data).mark_bar(cornerRadiusTopLeft=5, cornerRadiusTopRight=5, size=22).encode(
        x=x,
        xOffset=alt.XOffset("condition:N", sort=["calm", weather_label]),
        y=alt.Y("late_pct:Q", title="Late (%)"),
        color=alt.Color("condition:N", scale=alt.Scale(domain=["calm", weather_label], range=[CALM_COLOUR, BLUE]),
                        legend=alt.Legend(title=None, orient="top")),
        opacity=alt.condition("datum.enough", alt.value(1.0), alt.value(0.3)),
        tooltip=tooltip,
    )
    return _style(bars, 270)
