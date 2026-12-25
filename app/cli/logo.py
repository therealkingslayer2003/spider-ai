"""The spider from ``logo.png`` as terminal art.

As in the picture, the eyes, the smile and the circuit lines are white on a darker
body; the body is gray here, because black would vanish on a black screen. A character
shows two by two pixels in at most two shades, so 80 by 26 pixels take 40 by 13.
"""

from textual.content import Content

from app.cli.theme import BLACK, GRAY, WHITE

_SHADES = {" ": BLACK, "o": GRAY, "#": WHITE}

# Indexed by which quarters are drawn: top left, top right, bottom left, bottom right.
_QUARTERS = " ▗▖▄▝▐▞▟▘▚▌▙▀▜▛█"

_PIXELS = (
    "                                     oooooo                                     ",
    "                                oooooooooooooooo                                ",
    "             oooooo          oooooooooo##oooooooooo          oooooo             ",
    "          oooooo oooo      ooooooooooo####ooooooooooo      oooo oooooo          ",
    "       oooooo     oooo    ooooooooooooo##ooooooooooooo    oooo     oooooo       ",
    "     ooooo         oooo  oooooooo###ooo##ooo###oooooooo  oooo         ooooo     ",
    "                     oo ooooooooo###ooo##ooo###ooooooooo oo                     ",
    "            ooo        ooooooooooo#oooo##oooo#ooooooooooo        ooo            ",
    "         ooooooooo     ooooooooooo#oooo##oooo#ooooooooooo     ooooooooo         ",
    "      oooooo   oooooo  ooooooooo################ooooooooo  oooooo   oooooo      ",
    "    ooooo         ooooooooooo####oooooo##oooooo####ooooooooooo         ooooo    ",
    " ooooo               ooooo###oooooooooooooooooooooo###ooooo               ooooo ",
    " ooo          ooooo   oo###oooooooooooooooooooooooooo###oo   ooooo          ooo ",
    "            oooooooooooooooooooooooooooooooooooooooooooooooooooooooo            ",
    "           oooo      ooooooo######oooooooooooo######ooooooo      oooo           ",
    "          oooo         ooo#####  ###oooooooo#####  ###ooo         oooo          ",
    "         ooo     ooooooooo##      ##oooooooo##      ##ooooooooo     ooo         ",
    "       oooo     ooooo   oo###    ###oooooooo###    ###oo   ooooo     oooo       ",
    "      oooo      ooo      ooo######oooooooooooo######ooo      ooo      oooo      ",
    "     oooo      oooo       oooooooooo##oooo##oooooooooo       oooo      oooo     ",
    "               ooo          oooooooooo####oooooooooo          ooo               ",
    "               ooo              oooooooooooooooo              ooo               ",
    "              oooo                                            oooo              ",
    "              oooo                                            oooo              ",
    "              oooo                                            oooo              ",
    "                                                                                ",
)


def logo() -> Content:
    lines = []
    for top, bottom in zip(_PIXELS[::2], _PIXELS[1::2], strict=True):
        cells = [
            _cell(top[x : x + 2] + bottom[x : x + 2]) for x in range(0, len(top), 2)
        ]
        lines.append(Content.assemble(*cells))
    return Content("\n").join(lines)


def _cell(pixels: str) -> tuple[str, str]:
    """One character: its first pixel's shade is the background, the other is drawn."""
    back = pixels[0]
    drawn = next((pixel for pixel in pixels if pixel != back), back)
    quarters = int("".join("1" if pixel != back else "0" for pixel in pixels), 2)
    return _QUARTERS[quarters], f"{_SHADES[drawn]} on {_SHADES[back]}"
