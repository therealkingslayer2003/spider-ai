"""The spider from ``logo.png`` as terminal art.

As in the picture, the eyes, the smile and the circuit lines are white on a darker
body; the body is gray here, because black would vanish on a black screen. A character
shows two by two pixels in at most two shades, so 80 by 26 pixels take 40 by 13.

A pose repaints a few pixels of the resting spider, and ``Logo`` plays the poses.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from itertools import chain, cycle
from typing import Literal

from textual.content import Content
from textual.widgets import Static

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


# For the header that stays while the chat scrolls: 28 by 10 pixels in 14 by 5.
_SMALL_PIXELS = (
    "   oo     oooooooo     oo   ",
    " oo  oo ooooo##ooooo oo  oo ",
    "o     oooooooooooooooo     o",
    "  oooo oooooooooooooo oooo  ",
    " oo  ooo####oooo####ooo  oo ",
    "oo    oo#  #oooo#  #oo    oo",
    "    oooo####oooo####oooo    ",
    "   oo ooooooo##ooooooo oo   ",
    "   oo    oooooooooo    oo   ",
    "   oo                  oo   ",
)

Pose = Literal["rest", "blink", "left", "right", "tap_left", "tap_right", "wave"]
_Patch = tuple[int, int, str]  # row, column, pixels


def _eyes(
    first_row: int, *rows: str, columns: tuple[int, int] = (26, 44)
) -> tuple[_Patch, ...]:
    return tuple(
        (first_row + number, column, pixels)
        for number, pixels in enumerate(rows)
        for column in columns
    )


_BIG_POSES: dict[Pose, tuple[_Patch, ...]] = {
    "rest": (),
    "blink": _eyes(
        14, "oooooooooo", "oooooooooo", "##oooooo##", "oo######oo", "oooooooooo"
    ),
    "left": _eyes(15, "####  ####", "#      ###", "##    ####"),
    "right": _eyes(15, "######  ##", "###      #", "####    ##"),
    "tap_left": ((23, 14, "    "), (24, 14, "    ")),
    "tap_right": ((23, 62, "    "), (24, 62, "    ")),
    "wave": (
        (0, 3, "ooooo"),
        (1, 5, "oooooo"),
        (2, 7, "oooooo"),
        (4, 7, "      "),
        (5, 5, "     "),
    ),
}

_SMALL_POSES: dict[Pose, tuple[_Patch, ...]] = {
    "rest": (),
    "blink": _eyes(4, "oooo", "####", "oooo", columns=(8, 16)),
    "left": _eyes(5, "  ##", columns=(8, 16)),
    "right": _eyes(5, "##  ", columns=(8, 16)),
    "tap_left": ((9, 3, "  "),),
    "tap_right": ((9, 23, "  "),),
    "wave": ((0, 0, "oo"), (2, 0, " ")),
}


@dataclass(frozen=True)
class Art:
    rest: tuple[str, ...]
    poses: dict[Pose, tuple[_Patch, ...]]


BIG = Art(_PIXELS, _BIG_POSES)
SMALL = Art(_SMALL_PIXELS, _SMALL_POSES)

_GREETING: tuple[tuple[Pose, float], ...] = (
    ("rest", 0.6),
    ("wave", 0.25),
    ("rest", 0.25),
    ("wave", 0.25),
    ("rest", 0.25),
    ("wave", 0.25),
)
# Mostly at rest, so that it does not pull the eye away from the text.
_IDLE: tuple[tuple[Pose, float], ...] = (
    ("rest", 3.0),
    ("blink", 0.15),
    ("rest", 2.5),
    ("left", 0.9),
    ("right", 0.9),
    ("rest", 2.0),
    ("tap_left", 0.15),
    ("rest", 0.15),
    ("tap_right", 0.15),
    ("rest", 0.15),
    ("tap_left", 0.15),
    ("rest", 2.5),
    ("blink", 0.15),
    ("rest", 0.15),
    ("blink", 0.15),
)


class Logo(Static):
    """The spider, a little alive; still when TEXTUAL_ANIMATIONS=none is set."""

    def __init__(self, art: Art, *, classes: str) -> None:
        super().__init__(logo(art), classes=f"logo {classes}")
        self._art = art
        self._poses: Iterator[tuple[Pose, float]] = chain(_GREETING, cycle(_IDLE))

    def on_mount(self) -> None:
        if self.app.animation_level != "none":
            self._next_pose()

    def _next_pose(self) -> None:
        pose, seconds = next(self._poses)
        # The size never changes, so the chat below is not laid out again.
        self.update(logo(self._art, pose), layout=False)
        self.set_timer(seconds, self._next_pose)


def pixels(art: Art, pose: Pose = "rest") -> list[str]:
    rows = list(art.rest)
    for row, column, patch in art.poses[pose]:
        rows[row] = rows[row][:column] + patch + rows[row][column + len(patch) :]
    return rows


def logo(art: Art, pose: Pose = "rest") -> Content:
    lines = []
    rows = pixels(art, pose)
    for top, bottom in zip(rows[::2], rows[1::2], strict=True):
        cells = [
            _cell(top[x : x + 2] + bottom[x : x + 2]) for x in range(0, len(top), 2)
        ]
        lines.append(Content.assemble(*cells))
    return Content("\n").join(lines)


def _cell(quarter_pixels: str) -> tuple[str, str]:
    """One character: one shade is the background, the other is drawn.

    Black is the background where there is any: drawn over gray, it would leave thin
    gray lines in terminals whose block characters do not fill the whole line height.
    """
    back = " " if " " in quarter_pixels else quarter_pixels[0]
    drawn = next((pixel for pixel in quarter_pixels if pixel != back), back)
    quarters = int(
        "".join("1" if pixel != back else "0" for pixel in quarter_pixels), 2
    )
    return _QUARTERS[quarters], f"{_SHADES[drawn]} on {_SHADES[back]}"
