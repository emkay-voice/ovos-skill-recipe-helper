# Copyright 2026 emkay-voice
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""The recipe on a screen: cards with what you need, and one step at a
time while you cook.

A card is an SVG picture (800 x 480, the Mark II's screen) shown with the
system image page, as the exercise coach shows its pictures - so it looks
the same on Emkay, a Mark II and any other OpenVoiceOS screen, and needs
nothing fetched. White and grey text on Emkay's dark background, the
skill's tomato red for the headings.

A list of ingredients longer than one card is split over several. The
steps are shown one at a time, big (step_card), as the skill reads them.
"""
from xml.sax.saxutils import escape

WIDTH, HEIGHT = 800, 480
COLOUR = "#D4483B"          # the icon's tile colour
BACKGROUND = "#05070a"
TEXT, DIM = "#ffffff", "#c7d0dc"

TITLE_SIZE, BODY_SIZE = 34, 24
LINE = 32                    # line height of the body text
TOP = 112                    # where the body starts, under title and heading
BOTTOM = HEIGHT - 40        # room for the page number under it
MARGIN, INDENT = 36, 30
#: a line of body text holds about this many characters (an average
#: letter is a little over half as wide as the font is high)
CHARS = int((WIDTH - 2 * MARGIN - INDENT) / (BODY_SIZE * 0.52))
LINES = (BOTTOM - TOP) // LINE
GAP = 6                      # between two items: about a fifth of a line


def wrap(text, width):
    """Text broken into lines of at most `width` characters, at spaces
    (a word longer than a line gets a line of its own)."""
    lines, line = [], ""
    for word in text.split():
        if line and len(line) + 1 + len(word) > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}" if line else word
    if line:
        lines.append(line)
    return lines or [""]


def _fit(text, width):
    """A title shortened to fit one line."""
    return text if len(text) <= width else text[:width - 1].rstrip() + "…"


def _card(title, heading, items, numbered, page, pages):
    """One card: the recipe's title, a heading, and the items wrapped.
    items are (number, text): number counts from 1 within its part, and
    is None for the rest of an item too long for the card before."""
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" '
           f'viewBox="0 0 {WIDTH} {HEIGHT}" font-family="sans-serif">',
           f'<rect width="{WIDTH}" height="{HEIGHT}" fill="{BACKGROUND}"/>',
           f'<rect x="0" y="0" width="12" height="{HEIGHT}" fill="{COLOUR}"/>',
           f'<text x="{MARGIN}" y="56" fill="{TEXT}" font-size="{TITLE_SIZE}" font-weight="bold">'
           f'{escape(_fit(title, int((WIDTH - 2 * MARGIN) / (TITLE_SIZE * 0.55))))}</text>',
           f'<text x="{MARGIN}" y="92" fill="{COLOUR}" font-size="20" font-weight="bold" '
           f'letter-spacing="2">{escape(heading.upper())}</text>']
    y = TOP + BODY_SIZE
    for number, text in items:
        if number is not None:
            mark = f"{number}." if numbered else "•"
            out.append(f'<text x="{MARGIN}" y="{y}" fill="{COLOUR}" font-size="{BODY_SIZE}" '
                       f'font-weight="bold">{mark}</text>')
        for line in wrap(text, CHARS):
            out.append(f'<text x="{MARGIN + INDENT + (8 if numbered and (number or 0) > 9 else 0)}" '
                       f'y="{y}" fill="{DIM}" font-size="{BODY_SIZE}">{escape(line)}</text>')
            y += LINE
        y += GAP
    if pages > 1:
        out.append(f'<text x="{WIDTH - MARGIN}" y="{HEIGHT - 18}" fill="{DIM}" font-size="18" '
                   f'text-anchor="end">{page}/{pages}</text>')
    out.append("</svg>")
    return "\n".join(out)


def _pages(items):
    """Items split into runs that fit a card, as (number, text). An item
    taller than a whole card is cut into card-high pieces, so nothing runs
    off the screen; only its first piece carries the number."""
    pages, page, used = [], [], 0
    for number, item in enumerate(items, 1):
        lines = wrap(item, CHARS)
        while len(lines) > LINES:
            if page:
                pages.append(page)
                page, used = [], 0
            pages.append([(number, " ".join(lines[:LINES]))])
            lines, number = lines[LINES:], None
        height = len(lines) + GAP / LINE
        if used + height > LINES and page:
            pages.append(page)
            page, used = [], 0
        page.append((number, " ".join(lines)))
        used += height
    if page:
        pages.append(page)
    return pages


def cards(recipe, ingredients_heading, steps_heading):
    """The recipe's cards in order, each as (part, texts, svg): part is
    "ingredients" or "steps", texts what is on that card (the pieces of
    an item cut over two cards each on its own card) - so the skill can
    read aloud what the card shows."""
    runs = ([("ingredients", p) for p in _pages(recipe["ingredients"])]
            + [("steps", p) for p in _pages(recipe["steps"])])
    out = []
    for page, (part, items) in enumerate(runs, 1):
        heading = steps_heading if part == "steps" else ingredients_heading
        svg = _card(recipe["title"], heading, items, part == "steps", page, len(runs))
        out.append((part, items, svg))
    return out


STEP_SIZES = (34, 30, 26, 22)   # the step's text, as big as it fits


def step_card(title, heading, step):
    """One step, big, to cook by: the recipe's title, "Step 3 of 8" and the
    step's text at the largest size that fits the card."""
    for size in STEP_SIZES:
        chars = int((WIDTH - 2 * MARGIN) / (size * 0.52))
        lines = wrap(step, chars)
        line = int(size * 1.35)
        if TOP + len(lines) * line <= HEIGHT - 20:
            break
    else:     # even the smallest doesn't fit: cut it, the voice reads it all
        lines = lines[:(HEIGHT - 20 - TOP) // line]
        lines[-1] = lines[-1] + " …"
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" '
           f'viewBox="0 0 {WIDTH} {HEIGHT}" font-family="sans-serif">',
           f'<rect width="{WIDTH}" height="{HEIGHT}" fill="{BACKGROUND}"/>',
           f'<rect x="0" y="0" width="12" height="{HEIGHT}" fill="{COLOUR}"/>',
           f'<text x="{MARGIN}" y="56" fill="{TEXT}" font-size="{TITLE_SIZE}" font-weight="bold">'
           f'{escape(_fit(title, int((WIDTH - 2 * MARGIN) / (TITLE_SIZE * 0.55))))}</text>',
           f'<text x="{MARGIN}" y="92" fill="{COLOUR}" font-size="20" font-weight="bold" '
           f'letter-spacing="2">{escape(heading.upper())}</text>']
    y = TOP + size
    for text_line in lines:
        out.append(f'<text x="{MARGIN}" y="{y}" fill="{TEXT}" font-size="{size}">{escape(text_line)}</text>')
        y += line
    out.append("</svg>")
    return "\n".join(out)


def choices_card(title, heading, options):
    """What you can make: the options numbered, so "the second" is easy."""
    return _card(title, heading, list(enumerate(options, 1)), True, 1, 1)
