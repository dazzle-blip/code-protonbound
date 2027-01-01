"""Drop text from an email that a person looking at it could not see.

Hidden text is a cheap way to slip instructions to a model past the human who would otherwise
notice them. This covers the common tricks (hiding styles, unreadable sizes, text coloured like
its background, invisible Unicode) using a small subset of CSS. It is a filter, not a browser:
when it cannot tell, it keeps the text, so the untrusted-content fence still matters.
"""

from __future__ import annotations

import re
from typing import NamedTuple

from bs4 import BeautifulSoup, Tag
from bs4.element import NavigableString, PreformattedString

# -- invisible characters --------------------------------------------------------------

#: Characters that render as nothing. Zero-width joiners (emoji, Persian, Indic scripts) and the
#: emoji variation selectors are left alone because removing them changes what is displayed.
_INVISIBLE_RE = re.compile(
    "(\U0001F3F4[\U000E0030-\U000E007A]{1,6}\U000E007F)"  # a regional flag emoji: keep
    "|[\u00ad\u034f\u115f\u1160\u180e\u200b\u200e\u200f\u202a-\u202e\u2060-\u206f"
    "\u3164\ufeff\uffa0\U000E0000-\U000E0FFF]"
)


def strip_invisible(text: str) -> str:
    return _INVISIBLE_RE.sub(lambda m: m.group(1) or "", text)


# -- a small subset of CSS -------------------------------------------------------------

#: Bounds on work for hostile input; ordinary emails are far below them.
_MAX_CSS_CHARS = 500_000
_MAX_RULES = 2_000
_MAX_RULE_CHECKS = 200_000
_MAX_ANCESTORS = 50
_MAX_VALUE_CHARS = 200

_PROPS = frozenset(
    "display visibility opacity font font-size color background background-color "
    "background-image height max-height min-height width min-width overflow overflow-x "
    "overflow-y padding padding-top padding-bottom position left right top bottom clip "
    "clip-path text-indent transform margin-left margin-top".split()
)
_BACKGROUND = frozenset({"background", "background-color", "background-image"})
_UNSET = frozenset({"inherit", "initial", "unset", "revert", ""})

_COMPOUND_RE = re.compile(r"(\*|[a-z][\w-]*)?((?:[.#][\w-]+)*)$", re.IGNORECASE)
#: Pseudo-classes that pick elements by position, so the rule applies without interaction.
_STRUCTURAL_RE = re.compile(r":(?:first|last|nth|only)-[\w-]+(?:\([^)]*\))?")
_LENGTH_RE = re.compile(r"(-?(?:\d{1,9}(?:\.\d{0,9})?|\.\d{1,9}))\s*(px|pt|em|rem|%|)$")


class _Compound(NamedTuple):
    tag: str
    id: str
    classes: frozenset[str]


class _Rule(NamedTuple):
    chain: tuple[_Compound, ...]  # ancestors ..., the element itself
    specificity: tuple[int, int, int]
    declarations: list[tuple[str, str, bool]]
    exact: bool  # False: we can't evaluate the selector, only see that it may apply


def _declarations(css: str) -> list[tuple[str, str, bool]]:
    css = re.sub(r"/\*.*?(?:\*/|$)", "", css[:_MAX_CSS_CHARS], flags=re.DOTALL)
    css = re.sub(r"\\([0-9a-fA-F]{1,6})\s?", _unescape, css)
    found = []
    for item in css.split(";"):
        name, _, value = item.partition(":")
        name = name.strip().lower()
        if name in _PROPS:
            value = value.strip()[:_MAX_VALUE_CHARS].lower()
            plain = re.sub(r"\s*!\s*important$", "", value)
            found.append((name, plain, plain != value))
    return found


def _unescape(match: re.Match) -> str:
    code = int(match.group(1), 16)
    return chr(code) if 0 < code < 0x110000 else ""


def _compound(text: str) -> _Compound | None:
    match = _COMPOUND_RE.match(text)
    if not text or not match:
        return None
    names = re.findall(r"([.#])([\w-]+)", match.group(2))
    return _Compound(
        "" if match.group(1) in (None, "*") else match.group(1).lower(),
        next((n for kind, n in names if kind == "#"), ""),
        frozenset(n for kind, n in names if kind == "."),
    )


def _selector(text: str) -> tuple[tuple[_Compound, ...], bool] | None:
    """Parse a selector to (chain, exact), or None if it can be ignored."""

    text = text.strip()
    simplified = _STRUCTURAL_RE.sub("", text)
    exact = simplified == text
    if ":" in simplified:
        return None  # :hover, ::before and the like don't describe the message at rest
    if re.search(r"[>+~\[]", simplified):
        exact = False
        simplified = re.sub(r"\[[^\]]*\]?", "", simplified)
        simplified = re.split(r"[>+~\s]", simplified.strip())[-1]
    chain = [_compound(part) for part in simplified.split()[:10]]
    if not chain or None in chain:
        return None
    return tuple(c for c in chain if c), exact


def _rules(css: str) -> list[_Rule]:
    css = re.sub(r"/\*.*?(?:\*/|$)|<!--|-->", "", css[:_MAX_CSS_CHARS], flags=re.DOTALL)
    rules: list[_Rule] = []
    start = 0
    skip_depth = 0  # inside an at-rule that doesn't apply
    prelude = ""
    for brace in re.finditer(r"[{}]", css):
        chunk = css[start : brace.start()]
        start = brace.end()
        if skip_depth:
            skip_depth += 1 if brace.group() == "{" else -1
            continue
        if brace.group() == "{":
            prelude = chunk.rpartition(";")[2].strip()  # drop any @import/@charset before it
            if prelude.startswith("@"):
                # Conditional styles (phone widths, dark mode) don't describe the default view.
                if not re.fullmatch(r"@media\s+(only\s+)?(all|screen)", prelude.lower()):
                    skip_depth = 1
                prelude = ""
            continue
        if prelude and (declarations := _declarations(chunk)):
            for text in prelude[:2000].split(","):
                if parsed := _selector(text):
                    chain, exact = parsed
                    rules.append(_Rule(chain, _specificity(chain), declarations, exact))
            if len(rules) >= _MAX_RULES:
                break
        prelude = ""
    return rules[:_MAX_RULES]


def _specificity(chain: tuple[_Compound, ...]) -> tuple[int, int, int]:
    return (
        sum(bool(c.id) for c in chain),
        sum(len(c.classes) for c in chain),
        sum(bool(c.tag) for c in chain),
    )


def _attr(el: Tag, name: str) -> str:
    value = el.get(name)
    return " ".join(value) if isinstance(value, list) else str(value or "")


def _is(el: Tag, compound: _Compound) -> bool:
    return (
        (not compound.tag or el.name.lower() == compound.tag)
        and (not compound.id or _attr(el, "id") == compound.id)
        and (not compound.classes or compound.classes <= set(_attr(el, "class").split()))
    )


class _Stylesheet:
    """Rules indexed by what the element itself must have, so few are checked per element."""

    def __init__(self, css: str) -> None:
        self._index: dict[str, list[tuple[int, _Rule]]] = {}
        self._checks = 0
        for order, rule in enumerate(_rules(css)):
            last = rule.chain[-1]
            if last.id:
                key = "#" + last.id
            elif last.classes:
                key = "." + min(last.classes)
            else:
                key = last.tag or "*"
            self._index.setdefault(key, []).append((order, rule))

    def _matches(self, el: Tag, rule: _Rule) -> bool:
        if not _is(el, rule.chain[-1]):
            return False
        wanted = list(rule.chain[:-1])
        for _, ancestor in zip(range(_MAX_ANCESTORS), el.parents, strict=False):
            if not wanted:
                break
            self._checks += 1
            if _is(ancestor, wanted[-1]):
                wanted.pop()
        return not wanted

    def style_of(self, el: Tag) -> dict[str, str]:
        """The element's own declared values, after the cascade."""

        won: dict[str, tuple[tuple, str]] = {}

        def declare(rank: tuple, declarations: list[tuple[str, str, bool]]) -> None:
            for name, value, important in declarations:
                # Shorthands compete with the longhands they set.
                slot = {"font": "font-size", "background-color": "background"}.get(name, name)
                if name == "font":
                    value = _font_shorthand_size(value)
                full = (important, *rank)
                if slot not in won or full >= won[slot][0]:
                    won[slot] = (full, value)

        if self._index:
            keys = ["*", el.name.lower(), "#" + _attr(el, "id")]
            keys += ["." + c for c in set(_attr(el, "class").split())]
            for key in keys:
                for order, rule in self._index.get(key, ()):
                    self._checks += 1
                    if self._checks > _MAX_RULE_CHECKS:
                        break
                    if not self._matches(el, rule):
                        continue
                    declarations = rule.declarations
                    if not rule.exact:
                        # It may or may not apply. All that is safe to conclude is that the
                        # background can no longer be assumed.
                        declarations = [
                            ("background", "unknown", False)
                            for name, _, _ in declarations if name in _BACKGROUND
                        ]
                    declare((0, rule.specificity, order), declarations)
        if inline := _attr(el, "style"):
            declare((1, (0, 0, 0), 0), _declarations(inline))
        return {name: value for name, (_, value) in won.items()}


def _font_shorthand_size(value: str) -> str:
    match = re.search(r"(?:^|\s)(0|[\d.]{1,12}(?:px|pt|em|rem|%))(?=[\s/]|$)", value)
    return match.group(1) if match else ""


def _length(value: str | None, base: float = 16.0) -> float | None:
    """A CSS length in pixels; percentages and ems are relative to ``base``."""

    match = _LENGTH_RE.match((value or "").strip())
    if not match:
        return None
    number, unit = float(match.group(1)), match.group(2)
    if not unit:
        return number  # HTML attributes, and CSS's unitless zero
    return number * {"px": 1, "pt": 4 / 3, "em": base, "rem": 16, "%": base / 100}[unit]


# -- colours ---------------------------------------------------------------------------

_NAMED = {
    "white": "ffffff", "snow": "fffafa", "ivory": "fffff0", "ghostwhite": "f8f8ff",
    "floralwhite": "fffaf0", "mintcream": "f5fffa", "azure": "f0ffff", "aliceblue": "f0f8ff",
    "whitesmoke": "f5f5f5", "seashell": "fff5ee", "honeydew": "f0fff0", "black": "000000",
    "red": "ff0000", "green": "008000", "blue": "0000ff", "yellow": "ffff00",
    "gray": "808080", "grey": "808080", "silver": "c0c0c0", "navy": "000080",
    "lightgray": "d3d3d3", "lightgrey": "d3d3d3", "gainsboro": "dcdcdc",
}
_Color = tuple[float, float, float, float]  # r, g, b, alpha


def _color(value: str) -> _Color | None:
    value = value.strip().lower()
    if value == "transparent":
        return (0, 0, 0, 0)
    digits = _NAMED.get(value, value.lstrip("#"))
    if re.fullmatch(r"[0-9a-f]{3,8}", digits):
        if len(digits) in (3, 4):
            digits = "".join(c * 2 for c in digits)
        if len(digits) in (6, 8):
            r, g, b, a = (int((digits + "ff")[i : i + 2], 16) for i in (0, 2, 4, 6))
            return (r, g, b, a / 255)
    if match := re.fullmatch(r"rgba?\(([^()]*)\)", value):
        parts = [p for p in re.split(r"[\s,/]+", match.group(1)) if p]
        if len(parts) in (3, 4) and all(re.fullmatch(r"\d{0,5}\.?\d{0,5}%?", p) for p in parts):
            try:
                scale = (255, 255, 255, 1)
                numbers = [
                    float(p[:-1]) / 100 * s if p.endswith("%") else float(p)
                    for p, s in zip(parts, scale, strict=False)
                ]
            except ValueError:
                return None
            return tuple([*numbers, 1.0][:4])  # type: ignore[return-value]
    return None


# -- deciding what is visible ----------------------------------------------------------


class _State(NamedTuple):
    """What text inherits from the elements around it."""

    visible: bool = True
    font_size: float = 16.0
    indent: float = 0.0
    color: _Color | None = (0, 0, 0, 1)
    background: _Color | None = (255, 255, 255, 1)  # None: an image, or a value we can't read

    def shows_text(self) -> bool:
        if not self.visible or self.font_size <= 2 or self.indent <= -500:
            return False
        if self.color is None or self.background is None:
            return True
        if self.color[3] <= 0.05:
            return False
        return any(
            abs(a - b) > 12 for a, b in zip(self.color[:3], self.background[:3], strict=True)
        )


_CELLS = frozenset({"table", "tbody", "thead", "tfoot", "tr", "td", "th"})
#: Never displayed as message text.
_NOT_CONTENT = frozenset({"script", "style", "template", "title", "datalist"})


def _hides_subtree(el: Tag, style: dict[str, str]) -> bool:
    """True if nothing inside the element can be seen, whatever its children declare."""

    if "display" in style:
        if style["display"] == "none":
            return True
    elif el.has_attr("hidden"):
        return True
    opacity = _length(style.get("opacity"), base=1)
    if opacity is not None and opacity <= 0.05:
        return True
    if re.search(r"scale[xy]?\(\s*0?\.?0*\s*[,)]", style.get("transform", "")):
        return True

    def size(name: str) -> float | None:
        return _length(style.get(name))

    clipped = any(
        re.search(r"hidden|clip", style.get(name, ""))
        for name in ("overflow", "overflow-x", "overflow-y")
    )
    # Table cells grow to fit their content, so a tiny size doesn't hide anything there.
    if clipped and el.name.lower() not in _CELLS:
        heights = [h for h in (size("height"), size("max-height")) if h is not None]
        # Zero height plus padding is how responsive boxes keep their shape.
        room = any(
            re.search(r"[1-9]", style.get(name, ""))
            for name in ("padding", "padding-top", "padding-bottom", "min-height")
        )
        if heights and min(heights) <= 1 and not room:
            return True
        width = size("width")
        if width is not None and width <= 1 and "min-width" not in style:
            return True

    if style.get("position") in ("absolute", "fixed"):
        if any((size(side) or 0) <= -500 for side in ("left", "right", "top", "bottom")):
            return True
        if re.fullmatch(r"rect\((\s*[01](px)?[\s,]*){4}\)", style.get("clip", "")):
            return True
    if re.match(r"inset\(\s*(50|100)%", style.get("clip-path", "")):
        return True
    return any((size(side) or 0) <= -500 for side in ("margin-left", "margin-top"))


def _inherit(el: Tag, style: dict[str, str], outer: _State) -> _State:
    visible, font_size, indent, color, background = outer
    name = el.name.lower()

    if (value := style.get("visibility", "")) not in _UNSET:
        visible = value not in ("hidden", "collapse")
    if (length := _length(style.get("font-size"), base=outer.font_size)) is not None:
        font_size = length
    elif style.get("font-size", "") not in _UNSET:
        font_size = 16.0  # a keyword such as "small", or something we can't read
    if (length := _length(style.get("text-indent"))) is not None:
        indent = length

    value = style.get("color") or (
        _attr(el, "color") if name == "font" else _attr(el, "text") if name == "body" else ""
    )
    if value and value not in _UNSET:
        color = _color(value)
    elif name == "a" and el.has_attr("href") and value != "inherit":
        color = None  # links take the reader's own link colour, not the surrounding one

    value = style.get("background") or _attr(el, "bgcolor")
    if value not in _UNSET and value != "none":
        painted = _color(value)
        if painted is None:
            # A shorthand: use its colour only if nothing else in it could paint over that.
            words = [] if "(" in value else value.split()
            painted = next((c for w in words if (c := _color(w))), None)
        if painted is None or painted[3] >= 1:
            background = painted
        elif painted[3] > 0.05:
            background = None  # semi-transparent: depends on what is beneath
    image = style.get("background-image") or _attr(el, "background")
    if image not in _UNSET and image != "none":
        background = None

    return _State(visible, font_size, indent, color, background)


def remove_hidden(soup: BeautifulSoup) -> int:
    """Remove text that would not be visible, in place.

    Returns how many (non-space) characters of message text were removed.
    """

    sheet = _Stylesheet("\n".join(style.get_text() for style in soup.find_all("style")))
    for el in soup.find_all(list(_NOT_CONTENT)):
        if not el.decomposed:
            el.decompose()

    removed = 0
    stack: list[tuple[Tag, _State]] = [(soup, _State())]
    while stack:  # not recursive: nesting depth is up to the sender
        parent, outer = stack.pop()
        for node in list(parent.children):
            if isinstance(node, Tag):
                style = sheet.style_of(node)
                if _hides_subtree(node, style):
                    removed += _visible_length("".join(node.strings))
                    node.decompose()
                    continue
                del node["title"]  # a tooltip; Markdown links would spell it out
                stack.append((node, _inherit(node, style, outer)))
            elif isinstance(node, PreformattedString):
                node.extract()  # comments, doctypes and the like
            elif isinstance(node, NavigableString) and not outer.shows_text():
                if length := _visible_length(node):
                    removed += length
                    node.replace_with(" ")
    return removed


def _visible_length(text: str) -> int:
    return len(re.sub(r"\s+", "", strip_invisible(text).replace("\u200c", "")))
