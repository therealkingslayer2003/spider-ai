"""The palette: black, white and grays only. The stylesheet uses these names."""

from textual.theme import Theme

WHITE = "#ffffff"
LIGHT = "#c8c8c8"
GRAY = "#8a8a8a"
DARK = "#3a3a3a"
BLACK = "#000000"

SPIDER_THEME = Theme(
    name="spider",
    primary=WHITE,
    secondary=LIGHT,
    accent=WHITE,
    warning=LIGHT,
    error=WHITE,
    success=LIGHT,
    foreground=LIGHT,
    background=BLACK,
    surface=BLACK,
    panel="#1c1c1c",
    dark=True,
    variables={
        "strong": WHITE,
        "quiet": GRAY,
        "line": DARK,
        "input-cursor-background": WHITE,
        "input-cursor-foreground": BLACK,
        "input-selection-background": DARK,
        "screen-selection-background": DARK,
        "scrollbar": DARK,
        "scrollbar-hover": GRAY,
        "scrollbar-active": GRAY,
        "scrollbar-background": BLACK,
        "scrollbar-background-hover": BLACK,
        "scrollbar-background-active": BLACK,
        "link-color": LIGHT,
        "link-color-hover": BLACK,
        "link-background-hover": WHITE,
    },
)
