"""Look and feel shared by all pages: page header with logo, white cards, severity colours and badges.

Colours (one meaning each, the same on every page):
- severity levels 0-3: one blue ramp, light to dark (more severe = darker), validated as an ordinal ramp;
- calm weather: grey, it is the baseline everything is compared with;
- current conditions: status colours (green none, yellow light, orange moderate, red severe), always
  together with an icon and the level name, so the colour never carries the meaning alone.
The theme itself (background, fonts, badge colours) is in .streamlit/config.toml.
"""
from pathlib import Path

import pandas as pd
import streamlit as st

from classify import LEVEL_LABELS

ASSETS = Path(__file__).resolve().parent / "assets"
LOGO = ASSETS / "logo.svg"
ICON = ASSETS / "icon.svg"
TITLE = "Rail & Weather Lucerne"

LEVEL_COLOURS = {0: "#84b9f3", 1: "#338ced", 2: "#1b64be", 3: "#0e3d7e"}
CALM_COLOUR = "#9c9c9c"
STATUS = {  # level -> (badge colour, Material icon)
    0: ("green", ":material/check_circle:"),
    1: ("yellow", ":material/info:"),
    2: ("orange", ":material/warning:"),
    3: ("red", ":material/error:"),
}
TYPE_ICONS = {
    "rain": ":material/rainy:", "snow": ":material/weather_snowy:", "wind": ":material/air:",
    "heat": ":material/sunny:", "frost": ":material/severe_cold:", "thunderstorm": ":material/thunderstorm:",
    "icy": ":material/ac_unit:", "calm": ":material/partly_cloudy_day:",
}

CSS = """
<style>
  .stMainBlockContainer { padding-top: 3.6rem; max-width: 1440px; }
  header[data-testid="stHeader"] { background: transparent; }
  /* bigger logo and name at the top of the sidebar (st.logo caps the height otherwise) */
  [data-testid="stSidebarHeader"] { height: auto; padding-top: 1.4rem; padding-bottom: 0.6rem; }
  img[data-testid="stSidebarLogo"], img[data-testid="stLogo"] { height: 3.4rem; max-width: 100%; width: auto; }
  /* the same logo in the top bar when the sidebar is collapsed (and on a phone) */
  img[data-testid="stHeaderLogo"] { height: 2.6rem; max-width: 70vw; width: auto; }
  /* cards: st.container(key="card_...") */
  div[class*="st-key-card"] {
    background: #ffffff; border: 1px solid rgba(11, 11, 11, 0.07); border-radius: 16px;
    box-shadow: 0 1px 2px rgba(16, 24, 40, 0.04), 0 4px 12px rgba(16, 24, 40, 0.04);
    padding: 1.1rem 1.3rem 1.2rem 1.3rem;
  }
  /* metric tiles */
  div[data-testid="stMetric"] {
    background: #ffffff; border-radius: 16px; border: 1px solid rgba(11, 11, 11, 0.07);
    box-shadow: 0 1px 2px rgba(16, 24, 40, 0.04), 0 4px 12px rgba(16, 24, 40, 0.04);
    padding: 0.9rem 1.1rem;
  }
  div[data-testid="stMetricLabel"] p { color: #666666; font-size: 0.85rem; font-weight: 600; }
  /* page header: title block and pill wrap onto two lines on narrow screens */
  .rw-header { display: flex; flex-wrap: wrap; align-items: flex-start; gap: 0.8rem 1.5rem; margin-bottom: 0.4rem; }
  .rw-title { flex: 1 1 28rem; min-width: 0; }
  .rw-header h1 { font-size: 1.9rem; line-height: 1.15; margin: 0; padding: 0; color: #191919; }
  .rw-header .rw-sub { color: #666666; margin: 0.3rem 0 0 0; font-size: 1rem; max-width: 52rem; }
  .rw-pill { flex: 0 0 auto; margin-top: 0.3rem; background: #ffffff; border: 1px solid rgba(11, 11, 11, 0.08);
             border-radius: 999px; padding: 0.35rem 0.85rem; color: #191919; font-size: 0.85rem; white-space: nowrap; }
  .rw-pill b { color: #1b64be; }
  /* collapsed sidebar or phone: the logo sits in the top bar, so give the page more room below it */
  .stApp:has([data-testid="stSidebar"][aria-expanded="false"]) .stMainBlockContainer { padding-top: 5.2rem; }
  /* ... and a white bar behind the logo, so it stays readable when the page scrolls under it */
  .stApp:has([data-testid="stSidebar"][aria-expanded="false"]) header[data-testid="stHeader"] {
    background: #ffffff; box-shadow: 0 1px 0 rgba(11, 11, 11, 0.08), 0 2px 8px rgba(16, 24, 40, 0.05); }
  @media (max-width: 768px) {
    header[data-testid="stHeader"] {
      background: #ffffff; box-shadow: 0 1px 0 rgba(11, 11, 11, 0.08), 0 2px 8px rgba(16, 24, 40, 0.05); }
    .stMainBlockContainer { padding-top: 5.2rem; }
    .rw-header h1 { font-size: 1.7rem; }
  }
  /* the stop dropdown is the main control of the live view: a stronger label and border */
  div[class*="st-key-card_stop"] [data-testid="stWidgetLabel"] p { font-size: 1rem; font-weight: 700; color: #191919; }
  div[class*="st-key-card_stop"] [data-testid="stSelectbox"] .react-aria-ComboBox [role="group"] {
    border: 1.5px solid #257de0 !important; background: #ffffff !important; min-height: 2.9rem; font-size: 1.05rem; }
  div[class*="st-key-card_stop"] hr { margin: 0.4rem 0 0.8rem 0; }
  .rw-card-title { font-size: 1.05rem; font-weight: 700; color: #191919; margin: 0 0 0.1rem 0; }
  .rw-card-sub { color: #666666; font-size: 0.85rem; margin: 0 0 0.6rem 0; }
  /* level legend */
  .rw-legend { display: flex; flex-wrap: wrap; gap: 0.9rem; font-size: 0.82rem; color: #666666; margin-top: 0.2rem; }
  .rw-legend span { display: inline-flex; align-items: center; gap: 0.35rem; }
  .rw-legend i { width: 0.75rem; height: 0.75rem; border-radius: 3px; display: inline-block; }
</style>
"""


def setup() -> None:
    """Styles and the sidebar logo; call once per run, before the pages."""
    st.html(CSS)
    # The full logo with the name in both states: in the open sidebar and in the top bar when the sidebar is
    # collapsed (the default on a phone), so the app name is always visible.
    st.logo(str(LOGO), size="large")


def header(title: str, subtitle: str, pill: str | None = None) -> None:
    """Page title with a short explanation, and an optional pill (e.g. how much data is loaded).

    One flexible block: on a wide screen the pill sits on the right, on a narrow one it wraps below the
    subtitle instead of overlapping it. The logo and app name are in the sidebar / top bar (setup).
    """
    right = f'<div class="rw-pill">{pill}</div>' if pill else ""
    st.html(f'<div class="rw-header"><div class="rw-title"><h1>{title}</h1><p class="rw-sub">{subtitle}</p></div>'
            f'{right}</div>')


def card(name: str):
    """A white card: use as `with ui.card("levels"):`.

    height="stretch" fills the column, so cards side by side in one row end at the same height.
    """
    return st.container(key=f"card_{name}", height="stretch")


def card_title(title: str, subtitle: str | None = None) -> None:
    sub = f'<p class="rw-card-sub">{subtitle}</p>' if subtitle else ""
    st.html(f'<p class="rw-card-title">{title}</p>{sub}')


def level_legend(include_calm: bool = True) -> None:
    items = [f'<span><i style="background:{LEVEL_COLOURS[l]}"></i>{l} {LEVEL_LABELS[l]}</span>' for l in LEVEL_COLOURS]
    if include_calm:
        items.append(f'<span><i style="background:{CALM_COLOUR}"></i>calm baseline</span>')
    st.html(f'<div class="rw-legend">{"".join(items)}</div>')


def severity_badge(weather_type: str, level) -> None:
    """A coloured badge with icon and level name for one weather type; grey when unknown."""
    if pd.isna(level):
        st.badge(f"{weather_type}: unknown", icon=":material/help:", color="gray")
        return
    colour, icon = STATUS[int(level)]
    st.badge(f"{weather_type}: {LEVEL_LABELS[int(level)]}", icon=icon, color=colour)


def data_pill(coverage: pd.Series) -> str:
    return (f"<b>{int(coverage['days'])}</b> days loaded · {coverage['first_day']:%d.%m.} – "
            f"{coverage['last_day']:%d.%m.%Y}")
