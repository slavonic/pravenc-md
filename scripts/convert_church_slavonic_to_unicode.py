#!/usr/bin/env python3
"""
Convert text the site sets in legacy fonts to Unicode: Church Slavonic, Hebrew, Syriac,
Arabic, Ge'ez, Coptic, Glagolitic, and romanized (transliterated) text.

Church Slavonic is wrapped in <span class="cu">. pravenc.ru has encoded it in three ways
over time, and all three are handled:

1. Marker spans written by scrape_pravenc.py:
       <span class="legacy-font" data-font-id="26526">&#xE0CF;...</span>
   The text is in the site's Kiprian font encoding, which puts the glyphs in the Private
   Use Area at U+E0xx. Fonts 26526 and 26528 share this encoding.
2. Bare Kiprian PUA text, as left by scrapes that predate the marker spans (the site's
   <span class="cs-kiprian-text"> was dropped, leaving only the U+E0xx characters).
   No other font on the site uses U+E0xx, so these runs are unambiguous.
3. Images, the site's original scheme: ![](https://pravenc.ru/char/26526/xd1xe51/image.png).
   The URL spells out the same Kiprian font bytes, as xHH or as a literal ASCII character
   ("xd1xe51" is D1 E5 31), so it is decoded with the same mapping. (data/cu.json, the
   hand-made table of these URL chunks that the earlier version of this script used, is
   superseded by it.)

The other fonts (see FONTS) only occur as marker spans, either "legacy-font" ones or
"legacy-glyphs" ones, whose SVG glyph numbers are first translated to font codes:

- Romanized text becomes plain text, because most spans there are fragments of a word
  ("Kita" + macron + "b"). The site puts a no-break space after every span; it is dropped
  where the span continues a word.
- Hebrew, Syriac and Arabic are stored in visual order, left to right. The characters of
  each word and the words of each phrase are reversed, and the phrase becomes one span
  with dir="rtl". Where the printed edition broke a phrase across two lines, reversing it
  gives the wrong word order; those phrases are listed in data/char-maps/rtl_phrase_order.json.
- Ge'ez, Coptic and Glagolitic are wrapped in a span of their own class.

A passage is converted only if everything in it is known. If it has a code that is not in
the font's sheet, a font that is not listed here, or an SVG glyph from a version of the
site's sprite that has not been matched to the font, its marker span is left exactly as it
is, along with any spans directly next to it, and the reason is written to
data/unmapped_codes.txt. Once the sheet is completed and rebuilt, the next run converts it.
The exception is SVG glyph 0, the site's own missing-glyph box, which becomes [g0].

No markers are left in converted text, so re-running is safe. batch_scrape.py and
scrape_pravenc.py run this conversion themselves; run this script after editing a sheet.
"""

import argparse
import collections
import html
import json
import re
import sys
import unicodedata
from pathlib import Path

from build_pua_mapping import build_mapping
from _paths import (ARTICLES_DIR, KIPRIAN_PUA_MAPPING_FILE, KIPRIAN_PUA_SHEET, RTL_PHRASE_ORDER_FILE,
                    SVG_GLYPH_CODES_FILE, UNMAPPED_CODES_FILE,
                    legacy_font_mapping, legacy_font_sheet)

# Church Slavonic: font id -> (mapping file, class of the output span).
FONT_MAPS = {
    "26526": (KIPRIAN_PUA_MAPPING_FILE, "cu"),
    "26528": (KIPRIAN_PUA_MAPPING_FILE, "cu"),
}

# Other fonts: font id -> (mapping name, class of the output span). Romanized text has no
# class: it becomes plain text.
FONTS = {
    "26062": ("hrtimes97", None),
    "26150": ("transroman", None),
    "26310": ("sanskrit", None),
    "2712331": ("hebraica", "he"),
    "26088": ("shalom", "he"),
    "26094": ("syriac", "syr"),
    "26272": ("arabic", "ar"),
    "26110": ("geez", "gez"),
    "26056": ("coptic", "cop"),
    "26044": ("glagol", "glag"),
}
RTL_CLASSES = {"he", "syr", "ar"}
# Classes whose neighboring words are collected into one span.
PHRASE_CLASSES = RTL_CLASSES | {"gez"}
# In visual order a Hebrew or Syriac mark follows its letter, but an Arabic one precedes it.
MARKS_FOLLOW = {"he", "syr"}
MIRROR = str.maketrans("()[]<>«»", ")(][><»«")

MARKER_RE = re.compile(r'<span class="legacy-font" data-font-id="(\d+)">(.*?)</span>', re.S)
# Plain, angle-bracketed, and a doubly absolutized form found in some older scrapes:
# ![](<https://pravenc.ru/text/<https:/pravenc.ru/char/26526/xcexf2 /image.png>>)
IMAGE_RE = re.compile(r'!\[[^\]]*\]\(<?(?:https://pravenc\.ru/text/<)?https://?pravenc\.ru/char/'
                      r'(26526|26528)/(.*?)/image\.png>{0,2}\)')
IMAGE_BYTE_RE = re.compile(r'x([0-9a-fA-F]{2})|(.)', re.S)

# Spans whose content must not be touched by the bare-PUA pass.
PROTECTED_RE = re.compile(r'<span class="(?:cu|legacy-font|legacy-glyphs)"[^>]*>.*?</span>', re.S)
# A run of bare Kiprian text: words containing at least one U+E0xx character (letters in
# ordinary Cyrillic occasionally appear inside them), separated by spaces.
_KIPRIAN_WORD = r'[\u0300-\u036f\u0400-\u052f\u2de0-\u2dff\ua640-\ua69f]*[\ue000-\ue0ff][\ue000-\ue0ff\u0300-\u036f\u0400-\u052f\u2de0-\u2dff\ua640-\ua69f]*'
BARE_RUN_RE = re.compile(f'{_KIPRIAN_WORD}(?:[ \u00a0]+{_KIPRIAN_WORD})*')
PUA_RE = re.compile('[\ue000-\uf8ff]')
# Whether an article has anything to convert at all.
MAYBE_LEGACY_RE = re.compile(r'<span class="legacy-|/char/2652[68]/|[\ue000-\uf8ff]')


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_font_maps():
    """Return {font_id: ({pua_char: unicode}, span_class)}."""
    loaded = {}
    for font_id, (path, span_class) in FONT_MAPS.items():
        if path not in loaded:
            loaded[path] = {chr(int(k, 16)): v for k, v in load_json(path).items()}
        yield font_id, (loaded[path], span_class)


LEGACY_RE = re.compile(r'<span class="legacy-(?:font" data-font-id="(?P<font>\d+)">(?P<text>.*?)'
                       r'|glyphs" data-font-id="(?P<svgfont>\d+)"(?: data-sprite="(?P<sprite>[^"]*)")? data-glyphs="(?P<glyphs>[^"]*)">)</span>', re.S)
# What may stand between two words of one phrase: spaces and at most one line break.
PHRASE_GAP_RE = re.compile(r'[ \u00a0]*\n?[ \u00a0]*')
# Arabic article, with its assimilated forms: "al-", "ad-", "aš-", ...
ARTICLE_RE = re.compile(r"[aā]\w?[lrstdznšṣḍṭẓṯḏ]?-", re.I)
# Letters that stand alone in a span only because the site cut off the end of a word.
FINAL_LETTERS = ("h", "ḥ", "ʾ", "ʿ")
# Control characters that mark converted romanized text until normalize_latin() has run.
START, END = "\x02", "\x03"
LATIN_RUN_RE = re.compile(f"[^\\W\\d_]?[\u0300-\u036f]*(?:{START}[^{START}{END}]*{END}[^\\W\\d_]*[\u0300-\u036f]*)+")


def is_mark(ch):
    return unicodedata.combining(ch) != 0


def is_latin(ch):
    return ch.isalpha() and unicodedata.name(ch, "").startswith("LATIN")


def escape_markdown(text):
    return re.sub(r"([\\*_`])", r"\\\1", html.escape(text, quote=False))


def marker_font(m):
    return m["font"] or m["svgfont"]


def ends_in_vowel(text):
    letters = [c for c in unicodedata.normalize("NFD", text[-6:]) if not is_mark(c)]
    return bool(letters) and letters[-1].lower() in "aeiouə"


def redundant_space(after):
    """Whether the no-break space the site puts after a span separates nothing, given what follows."""
    if not after or after[0] in " \u00a0\n,.;:!?)]»…>'’”":
        return True
    if after[0] in "-/":    # "al-" + word, but not "word - translation"
        return after[1:2] not in ("", " ", "\u00a0", "\n", after[0])
    return False


def continues_word(font_id, before, text, after, next_text):
    """Whether the word goes on after a romanized span, across the site's no-break space.

    before and after are the plain text around the span; next_text is the text of the
    next span if that follows directly, else None.
    """
    if next_text is not None:
        after = next_text
        if next_text and is_mark(next_text[0]):
            return True
    if not text or not after or text[-1].isspace() or text[-1] in ",.;:!?)]»":
        return False
    previous = before[-1:]
    glued = previous != "" and (previous.isalpha() or is_mark(previous) or previous in "ʾʿ‘’'")
    single = len(text) == 1 and (text.isalpha() or text in FINAL_LETTERS)
    if single and text in FINAL_LETTERS and ends_in_vowel(before) and not previous.isupper():
        return text == "ʾ" and (next_text or "").rstrip(",.;:") == "š"      # "moše" + "h" ends the word
    if text[-1] == "-" or text.endswith(("-ʾ", "-ʿ")) or text in ("ʾ", "ʿ"):
        return True
    if not (after[0].isalpha() or after[0] in "ʾʿ‘'`-"):
        return False

    if next_text is None:
        if font_id == "26150":                          # mostly letters and marks inside a word
            return glued or len(text) <= 2
        if not (after[0].islower() and is_latin(after[0])):
            return False
        # A lone letter before another span ("qudd" + "â" + span) or before punctuation.
        return glued or after[1:2] == "<" or (font_id == "26310" and after[1:2] in ",.;:)")

    if ends_in_vowel(text) and (next_text == "a" or next_text.rstrip(",.;:!?)]»") in FINAL_LETTERS):
        return True
    if next_text in "āīūēō" and not ends_in_vowel(text):
        return True
    if next_text[0].isupper() or ARTICLE_RE.match(next_text):
        return False
    if all(map(is_mark, text)):
        return not (next_text[0] in "ʾʿ" and len(next_text) > 1)
    if not single:
        return False
    # A lone letter: "ğ" + "awhar", "z" + "e" + "baḥ", but "Y" + "ā" + "šaʿbī".
    return not glued or (text != "ā" and (previous.isupper() or ends_in_vowel(text) or next_text[0] in "aeiouə"))


class LegacyFonts:
    """Decodes the fonts in FONTS."""

    def __init__(self):
        self.maps, self.longest = {}, {}
        for font_id, (name, _) in FONTS.items():
            mapping = {"".join(chr(int(c, 16)) for c in k.split()): v
                       for k, v in load_json(legacy_font_mapping(name)).items()}
            self.maps[font_id] = mapping
            self.longest[font_id] = max(map(len, mapping))
        # In these every character is a font code; in the others plain ASCII is ordinary text.
        self.ascii_fonts = {f for f, mapping in self.maps.items() if not any(map(PUA_RE.search, mapping))}
        self.svg = load_json(SVG_GLYPH_CODES_FILE)
        self.phrase_order = load_json(RTL_PHRASE_ORDER_FILE)
        self.missing_glyphs = 0     # occurrences of SVG glyph 0, written as [g0]
        self.phrases = collections.defaultdict(set)     # article -> right-to-left phrases before reordering

    def unknown(self, m):
        """List what keeps the marker from being converted: codes, a font or an SVG sprite."""
        font_id = marker_font(m)
        if font_id in FONT_MAPS and m["font"]:
            return []       # convert_markers() has already dealt with it
        if font_id not in FONTS:
            return ["font"] if m["font"] or m["glyphs"].strip() else ["empty"]
        if m["font"]:
            unknown = []
            self.decode_codes(font_id, html.unescape(m["text"]), unknown)
            return unknown
        table = self.sprite_codes(m)
        if table is None:
            return [f"sprite {m['sprite'] or '(version not recorded)'}"]
        unknown, codes = [], ""
        for glyph in m["glyphs"].split():
            code = table.get(glyph)
            if code:
                codes += chr(int(code, 16))
            elif glyph != "0":
                unknown.append(f"g{glyph}")
        self.decode_codes(font_id, codes, unknown)
        return unknown

    def show(self, m):
        """The marker's text for the report: as stored, with unknown codes in brackets."""
        font_id = marker_font(m)
        if not m["font"]:
            known = font_id in FONTS and self.sprite_codes(m) is not None
            return "".join(self.decode(m, count=False)) if known else f"[glyphs {m['glyphs']}]"
        text = html.unescape(m["text"])
        chars = self.decode_codes(font_id, text) if font_id in FONTS else text
        return "".join(f"[{ord(c):04X}]" if PUA_RE.fullmatch(c) else c for c in chars)

    def sprite_codes(self, m):
        """Return {glyph: code} for the marker's sprite version, or None if it has not been matched.
        Markers written before the scraper recorded the version all use the first one listed."""
        versions = self.svg.get(marker_font(m), {})
        return versions.get(m["sprite"]) if m["sprite"] else next(iter(versions.values()), None)

    def decode(self, m, count=True):
        """Return the marker's text as a list of strings, one per character, as stored."""
        font_id = marker_font(m)
        if m["font"]:
            return self.decode_codes(font_id, html.unescape(m["text"]))
        table = self.sprite_codes(m)
        out, codes = [], ""
        for glyph in m["glyphs"].split():
            code = table.get(glyph)
            if code:
                codes += chr(int(code, 16))
                continue
            out += self.decode_codes(font_id, codes) + [f"[g{glyph}]"]
            codes = ""
            self.missing_glyphs += count
        return out + self.decode_codes(font_id, codes)

    def decode_codes(self, font_id, codes, unknown=None):
        """Map the codes, longest match first; add those with no mapping to the list unknown."""
        mapping, out, i = self.maps[font_id], [], 0
        while i < len(codes):
            for n in range(min(self.longest[font_id], len(codes) - i), 0, -1):
                if codes[i:i + n] in mapping:
                    out.append(mapping[codes[i:i + n]])
                    i += n
                    break
            else:
                ch = codes[i]
                if unknown is not None and (PUA_RE.match(ch) or font_id in self.ascii_fonts and not ch.isspace()):
                    unknown.append(f"{ord(ch):04X}")
                out.append(ch)
                i += 1
        return out

    @staticmethod
    def to_logical(chars, span_class):
        """Reverse a visually ordered run, keeping marks on their letters and numbers as they are."""
        clusters = []
        for ch in chars:
            if span_class in MARKS_FOLLOW and clusters and ch and is_mark(ch[0]):
                clusters[-1] += ch
            else:
                clusters.append(ch)
        text = [c.translate(MIRROR) if len(c) == 1 else c for c in reversed(clusters)]
        i = 0
        while i < len(text):
            j = i
            while j < len(text) and len(text[j]) == 1 and text[j].isdigit():
                j += 1
            text[i:j] = text[i:j][::-1]
            i = max(j, i + 1)
        return "".join(text)

    def phrase(self, markers, span_class, article):
        """Join the words of one phrase in reading order."""
        words = [self.decode(m) for m in markers]
        if span_class in RTL_CLASSES:
            words = [self.to_logical(w, span_class) for w in reversed(words)]
        else:
            words = ["".join(w) for w in words]
        text = ""
        for word in words:
            word = " ".join(word.split())
            # A lone mark belongs to the word before it, and Ge'ez punctuation follows it directly.
            attached = word and (all(map(is_mark, word)) or (span_class == "gez" and word[0] in "፡።፣፤፥፦፧"))
            text += word if attached or not text else f" {word}" if word else ""
        if span_class in RTL_CLASSES:
            self.phrases[article].add(text)
        return self.phrase_order.get(article, {}).get(text, text)

    def stale_phrase_orders(self):
        """Entries of the phrase order file that matched nothing in the articles just converted."""
        return [(article, phrase) for article in self.phrases
                for phrase in self.phrase_order.get(article, {}) if phrase not in self.phrases[article]]


class Converter:
    def __init__(self, font_maps):
        self.legacy = LegacyFonts()
        self.font_maps = dict(font_maps)
        self.kiprian = self.font_maps["26526"][0]
        self.counts = collections.Counter()      # (mode, font id) -> runs converted
        self.unknown = {}       # (font id, code or other reason) -> [(article, context)]
        self.empty = []         # articles with an SVG word the scraper could not read
        self.article = ""

    def decode(self, text, mapping):
        """Map every character the mapping covers. Return None if a Private Use Area
        character is not covered; the passage is then left as it is."""
        if any(PUA_RE.match(ch) and ch not in mapping for ch in text):
            return None
        return "".join(mapping.get(ch, ch) for ch in text)

    def note_unknown(self, font_id, reasons, m):
        # Show the surrounding text with nearby markers decoded as far as possible and the
        # passage itself in double brackets.
        readable = self.legacy.show
        before = LEGACY_RE.sub(readable, m.string[max(0, m.start() - 600):m.start()])
        after = LEGACY_RE.sub(readable, m.string[m.end():m.end() + 600])
        passage = LEGACY_RE.sub(readable, m.group(0))
        before, passage, after = (" ".join(re.sub(r"<[^>]*>|^[^<>]*>|<[^>]*$", "", t).split())
                                  for t in (before, passage, after))
        context = f"{before[-60:]} \u27e6{passage}\u27e7 {after[:40]}"
        context = PUA_RE.sub(lambda c: f"[{ord(c.group(0)):04X}]", context)
        for reason in reasons:
            self.unknown.setdefault((font_id, reason), []).append((self.article, context))

    def note_unknown_kiprian(self, font_id, text, m):
        self.note_unknown(font_id, [f"{ord(c):04X}" for c in text if PUA_RE.match(c) and c not in self.kiprian], m)

    def convert_markers(self, content):
        def sub(m):
            font_id, text = m.group(1), m.group(2)
            if font_id not in self.font_maps:
                return m.group(0)       # left to convert_legacy()
            mapping, span_class = self.font_maps[font_id]
            decoded = self.decode(html.unescape(text), mapping)
            if decoded is None:
                self.note_unknown_kiprian(font_id, html.unescape(text), m)
                return m.group(0)
            self.counts[("marker", font_id)] += 1
            return f'<span class="{span_class}">{html.escape(decoded, quote=False)}</span>'
        return MARKER_RE.sub(sub, content)

    def convert_bare(self, content):
        def convert_segment(segment):
            def sub(m):
                decoded = self.decode(m.group(0), self.kiprian)
                if decoded is None:
                    self.note_unknown_kiprian("26526", m.group(0), m)
                    return m.group(0)
                self.counts[("bare", "26526")] += 1
                return f'<span class="cu">{decoded}</span>'
            return BARE_RUN_RE.sub(sub, segment)

        out, pos = [], 0
        for m in PROTECTED_RE.finditer(content):
            out.append(convert_segment(content[pos:m.start()]))
            out.append(m.group(0))
            pos = m.end()
        out.append(convert_segment(content[pos:]))
        return "".join(out)

    def convert_images(self, content):
        def sub(m):
            code = m.group(2)
            if not code.strip():
                self.counts[("image", m.group(1))] += 1
                return ''
            pua = "".join(chr(0xE000 + int(b.group(1), 16)) if b.group(1) else
                          b.group(2) if b.group(2) == " " else chr(0xE000 + ord(b.group(2)))
                          for b in IMAGE_BYTE_RE.finditer(code))
            decoded = self.decode(pua, self.kiprian)
            if decoded is None:
                self.note_unknown_kiprian(m.group(1), pua, m)
                return m.group(0)
            self.counts[("image", m.group(1))] += 1
            return f'<span class="cu">{decoded}</span>'
        return IMAGE_RE.sub(sub, content)

    def convertible(self, markers):
        """Drop the markers that cannot be converted yet, and those directly next to them: word
        joins and right-to-left word order depend on the neighbors, so they have to wait too."""
        keep, cluster, waiting = [], [], False
        for m in markers + [None]:
            if cluster and (m is None or not PHRASE_GAP_RE.fullmatch(m.string, cluster[-1].end(), m.start())):
                keep += [] if waiting else cluster
                cluster, waiting = [], False
            if m is None:
                break
            font_id = marker_font(m)
            reasons = self.legacy.unknown(m)
            if reasons == ["empty"]:
                self.empty.append(self.article)
            elif reasons:
                self.note_unknown(font_id, reasons, m)
            cluster.append(m)
            waiting = waiting or bool(reasons) or font_id not in FONTS
        return keep

    def convert_legacy(self, content, article):
        """Convert the markers of every font in FONTS."""
        markers = self.convertible(list(LEGACY_RE.finditer(content)))
        if not markers:
            return content
        out, pos, i = [], 0, 0
        while i < len(markers):
            font_id = marker_font(markers[i])
            span_class = FONTS[font_id][1]
            group = [markers[i]]
            i += 1
            while (span_class in PHRASE_CLASSES and i < len(markers)
                   and FONTS[marker_font(markers[i])][1] == span_class
                   and PHRASE_GAP_RE.fullmatch(content, group[-1].end(), markers[i].start())):
                group.append(markers[i])
                i += 1
            for m in group:
                self.counts["glyphs" if m["svgfont"] else "marker", marker_font(m)] += 1

            out.append(content[pos:group[0].start()])
            pos = group[-1].end()
            # The site puts a no-break space after every span; decide what it stands for.
            nbsp = content.startswith("\u00a0", pos)
            pos += nbsp
            after = content[pos:pos + 2]

            if span_class is None:
                text = "".join(self.legacy.decode(group[0]))
                if text and is_mark(text[0]) and re.search(r"[^\W\d_]\n$", out[-1]):
                    out[-1] = out[-1][:-1]      # a line break between a letter and its mark
                before = "".join(out[-3:])[-12:].replace(START, "").replace(END, "")
                out.append(f"{START}{escape_markdown(text)}{END}")
                next_text = None
                if i < len(markers) and markers[i].start() == pos and FONTS[marker_font(markers[i])][1] is None:
                    next_text = "".join(self.legacy.decode(markers[i], count=False))
                if nbsp and (next_text is not None or not redundant_space(after)) \
                        and not continues_word(font_id, before, text, after, next_text):
                    out.append(" ")
                continue

            text = self.legacy.phrase(group, span_class, article)
            if text and all(map(is_mark, text)) and re.search(r'<span class="cu">[^<]*</span>$', "".join(out[-3:])):
                # The paerok (drawn from the Glagolitic font) inside a Church Slavonic word.
                word = out[-1][:-len("</span>")]
                out[-1] = word.rstrip() + text + word[len(word.rstrip()):]
                if content.startswith('<span class="cu">', pos):
                    pos += len('<span class="cu">')
                else:
                    out.append("</span>")
                continue
            core = text.strip()
            if core:
                direction = ' dir="rtl"' if span_class in RTL_CLASSES else ""
                start = text.index(core)
                out += [text[:start], f'<span class="{span_class}"{direction}>{html.escape(core, quote=False)}</span>',
                        text[start + len(core):]]
            if nbsp and not redundant_space(after):
                out.append(" ")
        out.append(content[pos:])
        return self.normalize_latin("".join(out))

    @staticmethod
    def normalize_latin(content):
        """Compose the letters of romanized words with their marks and remove the control characters."""
        content = LATIN_RUN_RE.sub(
            lambda m: unicodedata.normalize("NFC", m.group(0).replace(START, "").replace(END, "")), content)
        return content.replace(START, "").replace(END, "")

    def convert(self, content, article=""):
        self.article = article
        if not MAYBE_LEGACY_RE.search(content):
            return content
        content = self.convert_markers(content)
        content = self.convert_legacy(content, article)
        content = self.convert_bare(content)
        return self.convert_images(content)


def stale_mappings():
    """Sheets edited since their JSON was built (or with errors), as a list of names."""
    sheets = {KIPRIAN_PUA_SHEET: KIPRIAN_PUA_MAPPING_FILE}
    sheets.update((legacy_font_sheet(name), legacy_font_mapping(name)) for name, _ in FONTS.values())
    stale = []
    for sheet, built in sheets.items():
        mapping, errors, _, _ = build_mapping(sheet)
        if errors or not built.exists() or mapping != load_json(built):
            stale.append(sheet.name)
    return stale


def describe_unknown(font_id, reason):
    """Say what is unknown and what to do about it."""
    name = "kiprian_pua" if font_id in FONT_MAPS else FONTS[font_id][0] if font_id in FONTS else None
    if reason == "font":
        return f"font {font_id}: not a known font; it needs a sheet and an entry in FONTS"
    if reason == "no font":
        return "Private Use Area characters outside any marker; the scraper did not recognize their font"
    if reason.startswith("sprite"):
        return f"font {font_id} ({name}): new SVG {reason}; run match_svg_glyphs.py"
    if reason.startswith("g"):
        return f"font {font_id} ({name}): SVG glyph {reason[1:]} has no font code; run match_svg_glyphs.py"
    return f"font {font_id} ({name}): code {reason}; add it to {name}_map.ods"


def write_report(converter, path):
    lines = []
    for (font_id, reason), uses in sorted(converter.unknown.items(), key=lambda x: -len(x[1])):
        lines.append(f"{describe_unknown(font_id, reason)} [{len(uses)} uses]")
        lines += [f"    {article}: {context}" for article, context in uses[:5]]
        articles = sorted({article for article, _ in uses})
        if len(uses) > 5:
            lines.append(f"    all articles: {' '.join(articles)}")
    path.write_text("\n".join(lines) + "\n" if lines else "", encoding="utf-8")


def check_order(phrase):
    """Whether a right-to-left phrase starts or ends with a word that suggests a wrong word order."""
    words = phrase.split()
    return len(words) > 1 and (words[0] in ("بن", "ܒܪ") or words[-1] in
                               "ابن بن ابو أبو عبد دير بنو ܒܪ ܡܪܝ ܥܠ בן בר בית".split())


def convert_files(paths, dry_run=False, out=None, report=False) -> int:
    """Convert the given articles in place, or into the folder out. With report, list what
    could not be converted in data/unmapped_codes.txt."""
    stale = stale_mappings()
    if stale:
        print(f"Error: these sheets differ from the mappings built from them: {', '.join(stale)}\n"
              "Nothing was converted. Run build_pua_mapping.py --all, then convert_church_slavonic_to_unicode.py.",
              file=sys.stderr)
        return 2
    if out:
        out.mkdir(parents=True, exist_ok=True)
    converter = Converter(load_font_maps())

    changed = 0
    for path in paths:
        content = path.read_text(encoding="utf-8")
        before = sum(converter.counts.values())
        converted = converter.convert(content, path.stem)
        # Characters the scraper left without a font can only be reported.
        for m in re.finditer("[\ue000-\uf8ff]+", PROTECTED_RE.sub("", converted)):
            if not BARE_RUN_RE.search(m.group(0)):
                converter.note_unknown("", ["no font"], m)
        if converted == content:
            continue
        changed += 1
        n = sum(converter.counts.values()) - before
        if dry_run:
            print(f"Would convert {n} runs in {path.name}")
        else:
            target = out / path.name if out else path
            target.write_text(converted, encoding="utf-8")
            print(f"Converted {n} runs in {path.name}")

    print("-" * 50)
    print(f"Files {'that would change' if dry_run else 'changed'}: {changed} of {len(paths)}")
    labels = {"marker": "marker spans", "glyphs": "SVG words", "bare": "bare PUA runs", "image": "images"}
    for (mode, font_id), n in sorted(converter.counts.items()):
        print(f"  {labels[mode]}, font {font_id}: {n}")
    if converter.legacy.missing_glyphs:
        print(f"Letters missing on the site itself, shown as [g0]: {converter.legacy.missing_glyphs}")
    if converter.empty:
        print(f"SVG words the scraper could not read, in: {', '.join(converter.empty)}")
    stale = converter.legacy.stale_phrase_orders()
    if stale:
        print(f"Entries in {RTL_PHRASE_ORDER_FILE.name} that no longer match the text (was a sheet edited?):")
        for article, phrase in stale:
            print(f"  {article}: {phrase}")
    doubtful = [(article, phrase) for article, phrases in converter.legacy.phrases.items() for phrase in sorted(phrases)
                if phrase not in converter.legacy.phrase_order.get(article, {}) and check_order(phrase)]
    if doubtful:
        print("Right-to-left phrases whose word order may be wrong (see the README):")
        for article, phrase in doubtful:
            print(f"  {article}: {phrase}")
    if converter.unknown:
        print("NOT CONVERTED, because something in the passage is unknown:")
        for (font_id, reason), uses in sorted(converter.unknown.items(), key=lambda x: -len(x[1])):
            print(f"  {describe_unknown(font_id, reason)} [{len(uses)} uses]")
    if report:
        write_report(converter, UNMAPPED_CODES_FILE)
        if converter.unknown:
            print(f"The passages are listed in {UNMAPPED_CODES_FILE}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Convert text in the site's legacy fonts to Unicode")
    parser.add_argument("paths", nargs="*", type=Path,
                        help="Markdown files to convert (default: every article in articles/)")
    parser.add_argument("--dry-run", action="store_true", help="Report what would change without editing any file")
    parser.add_argument("--out", type=Path, metavar="DIR",
                        help="Write the converted files to DIR and leave the originals as they are")
    args = parser.parse_args(argv)
    return convert_files(args.paths or sorted(ARTICLES_DIR.glob("*.md")), args.dry_run, args.out,
                         report=not args.paths)


if __name__ == "__main__":
    raise SystemExit(main())
