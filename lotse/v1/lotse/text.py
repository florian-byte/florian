"""Textwerkzeuge: HTML/ADF zu Text, Abschnitte, Wörter für die Suche, Maskieren."""
from __future__ import annotations

import html
import re
from html.parser import HTMLParser

STOP = set("""
und oder der die das ein eine einer einem einen den dem des mit von bei für auf aus ist sind wird werden
nicht noch nur seit nach vor wir sie ihr ich uns unser unsere hallo guten tag gruß grüße viele bitte danke
dass sich auch alle paar heute gestern früh hat haben kann können geht wie was wenn dann aber schon mehr
sehr beim zum zur über unter immer wieder mal frau herr moin support statt etwa gern leute freundlichen
mfg liebe lieber sehr geehrte geehrter damen herren diese dieser dieses wurde wurden bin war waren
""".split())


def stem(w: str) -> str:
    return re.sub(r"(ungen|ung|en|er|es|e|n|s)$", "", w) if len(w) > 5 else w


def tokens(text: str, unique: bool = False) -> list[str]:
    words = re.sub(r"[^a-z0-9äöüß]+", " ", (text or "").lower()).split()
    out = [stem(w) for w in words if len(w) > 2 and w not in STOP]
    return list(dict.fromkeys(out)) if unique else out


class _Html(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "table", "ul", "ol"}

    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self.sections: list[list] = [["", []]]  # [überschrift, textteile]
        self._h = None
        self._skip = 0
        self.list_items = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
        if tag in ("h1", "h2", "h3", "h4"):
            self._h = []
        if tag == "li":
            self.list_items += 1
            self._text("\n- ")
        elif tag in self.BLOCK:
            self._text("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip -= 1
        if tag in ("h1", "h2", "h3", "h4") and self._h is not None:
            self.sections.append(["".join(self._h).strip(), []])
            self._h = None
        elif tag in self.BLOCK:
            self._text("\n")

    def handle_data(self, data):
        if self._skip:
            return
        if self._h is not None:
            self._h.append(data)
        self._text(data)

    def _text(self, t):
        self.parts.append(t)
        if self._h is None:
            self.sections[-1][1].append(t)


def _clean(t: str) -> str:
    t = html.unescape(t)
    t = re.sub(r"[ \t\xa0]+", " ", t)
    return re.sub(r"\n\s*\n+", "\n\n", t).strip()


def html_to_text(src: str) -> tuple[str, dict[str, str], int]:
    """Gibt (Text, {Überschrift: Abschnittstext}, Anzahl Listenpunkte) zurück."""
    p = _Html()
    p.feed(src or "")
    secs = {h: _clean("".join(parts)) for h, parts in p.sections if h}
    return _clean("".join(p.parts)), secs, p.list_items


def adf_to_text(node) -> str:
    """Jira Cloud liefert Beschreibungen und Kommentare im Atlassian Document Format."""
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    if isinstance(node, list):
        return "".join(adf_to_text(n) for n in node)
    t = node.get("type")
    if t == "text":
        return node.get("text", "")
    if t == "hardBreak":
        return "\n"
    inner = adf_to_text(node.get("content", []))
    if t == "listItem":
        return "- " + inner.strip() + "\n"
    if t in ("paragraph", "heading", "codeBlock", "blockquote", "tableRow", "bulletList", "orderedList"):
        return inner + "\n"
    return inner


_NAME = r"[A-ZÄÖÜ][a-zäöüß]+(?:-[A-ZÄÖÜ][a-zäöüß]+)?"


def mask(text: str, extra_names: list[str] | None = None) -> str:
    """Ersetzt Mail-Adressen, Telefonnummern und erkennbare Namen, bevor Text an ein externes Modell geht."""
    t = re.sub(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", "[E-MAIL]", text or "")
    t = re.sub(r"(?<![\w.])\+?\d[\d /().-]{6,}\d", "[TELEFON]", t)
    t = re.sub(r"\bIBAN\s*:?\s*[A-Z]{2}\d{2}[\dA-Z ]{10,30}", "IBAN [MASKIERT]", t)
    t = re.sub(rf"\b(Frau|Herr|Hr\.|Fr\.)\s+{_NAME}", r"\1 [NAME]", t)
    t = re.sub(rf"((?:Gruß|Grüße|Grüßen|Gruss|Regards|Danke)[,!]?\s*\n?\s*){_NAME}(\s+{_NAME})?", r"\1[NAME]", t)
    for n in extra_names or []:
        for part in [n] + n.split():
            if len(part) > 2:
                t = re.sub(rf"\b{re.escape(part)}\b", "[NAME]", t)
    return t
