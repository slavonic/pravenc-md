#!/usr/bin/env python3
"""
Convert legacy-font Church Slavonic in the articles to Unicode, wrapped in <span class="cu">.

pravenc.ru has encoded Church Slavonic in three ways over time, and all three are handled:

1. Marker spans written by scrape_pravenc.py:
       <span class="legacy-font" data-font-id="26526">&#xE0CF;...</span>
   The text is in the site's Kiprian font encoding, which puts the glyphs in the Private
   Use Area at U+E0xx. Fonts 26526 and 26528 share this encoding. Marker spans for other
   fonts (Hebrew, Syriac, ...) are left untouched until a mapping is added to FONT_MAPS.
2. Bare Kiprian PUA text, as left by scrapes that predate the marker spans (the site's
   <span class="cs-kiprian-text"> was dropped, leaving only the U+E0xx characters).
   No other font on the site uses U+E0xx, so these runs are unambiguous.
3. Images, the site's original scheme: ![](https://pravenc.ru/char/26526/xd1xe51/image.png).
   The URL spells out the same Kiprian font bytes, as xHH or as a literal ASCII character
   ("xd1xe51" is D1 E5 31), so it is decoded with the same mapping. (data/cu.json, the
   hand-made table of these URL chunks that the earlier version of this script used, is
   superseded by it.)

A code point with no mapping is left visible as [E0NN] so gaps are easy to find.
Converted text is wrapped in <span class="cu">, so re-running is safe.
"""

import argparse
import collections
import html
import json
import re
import sys
from pathlib import Path

from _paths import ARTICLES_DIR, KIPRIAN_PUA_MAPPING_FILE

# Font id -> (mapping file, class of the output span). Add Hebrew, Syriac, ... here once
# a mapping exists for them; see "Other scripts" in the README.
FONT_MAPS = {
    "26526": (KIPRIAN_PUA_MAPPING_FILE, "cu"),
    "26528": (KIPRIAN_PUA_MAPPING_FILE, "cu"),
}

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


class Converter:
    def __init__(self, font_maps):
        self.font_maps = dict(font_maps)
        self.kiprian = self.font_maps["26526"][0]
        self.counts = collections.Counter()      # (mode, font id) -> runs converted
        self.skipped = collections.Counter()     # font id -> marker spans with no mapping
        self.unmapped = collections.Counter()    # code -> occurrences left as [code]

    def decode(self, text, mapping):
        """Map every character the mapping covers (so ASCII-encoded fonts work too),
        and mark any Private Use Area character it does not."""
        out = []
        for ch in text:
            if ch in mapping:
                out.append(mapping[ch])
            elif PUA_RE.match(ch):
                code = f"{ord(ch):04X}"
                self.unmapped[code] += 1
                out.append(f"[{code}]")
            else:
                out.append(ch)
        return "".join(out)

    def convert_markers(self, content):
        def sub(m):
            font_id, text = m.group(1), m.group(2)
            if font_id not in self.font_maps:
                self.skipped[font_id] += 1
                return m.group(0)
            mapping, span_class = self.font_maps[font_id]
            self.counts[("marker", font_id)] += 1
            decoded = self.decode(html.unescape(text), mapping)
            return f'<span class="{span_class}">{html.escape(decoded, quote=False)}</span>'
        return MARKER_RE.sub(sub, content)

    def convert_bare(self, content):
        def convert_segment(segment):
            def sub(m):
                self.counts[("bare", "26526")] += 1
                return f'<span class="cu">{self.decode(m.group(0), self.kiprian)}</span>'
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
            self.counts[("image", m.group(1))] += 1
            code = m.group(2)
            if not code.strip():
                return ''
            pua = "".join(chr(0xE000 + int(b.group(1), 16)) if b.group(1) else
                          b.group(2) if b.group(2) == " " else chr(0xE000 + ord(b.group(2)))
                          for b in IMAGE_BYTE_RE.finditer(code))
            return f'<span class="cu">{self.decode(pua, self.kiprian)}</span>'
        return IMAGE_RE.sub(sub, content)

    def convert(self, content):
        content = self.convert_markers(content)
        content = self.convert_bare(content)
        return self.convert_images(content)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Convert legacy-font Church Slavonic in the articles to Unicode")
    parser.add_argument("paths", nargs="*", type=Path,
                        help="Markdown files to convert (default: every article in articles/)")
    parser.add_argument("--dry-run", action="store_true", help="Report what would change without editing any file")
    args = parser.parse_args(argv)

    converter = Converter(load_font_maps())
    paths = args.paths or sorted(ARTICLES_DIR.glob("*.md"))

    changed = 0
    for path in paths:
        content = path.read_text(encoding="utf-8")
        before = sum(converter.counts.values())
        converted = converter.convert(content)
        if converted == content:
            continue
        changed += 1
        n = sum(converter.counts.values()) - before
        if args.dry_run:
            print(f"Would convert {n} runs in {path.name}")
        else:
            path.write_text(converted, encoding="utf-8")
            print(f"Converted {n} runs in {path.name}")

    print("-" * 50)
    print(f"Files {'that would change' if args.dry_run else 'changed'}: {changed} of {len(paths)}")
    labels = {"marker": "marker spans", "bare": "bare PUA runs", "image": "images"}
    for (mode, font_id), n in sorted(converter.counts.items()):
        print(f"  {labels[mode]}, font {font_id}: {n}")
    if converter.skipped:
        print("Marker spans left as they are (no mapping for the font yet):")
        for font_id, n in sorted(converter.skipped.items()):
            print(f"  font {font_id}: {n}")
    if converter.unmapped:
        print("Codes with no mapping, left visible as [code]:")
        for code, n in converter.unmapped.most_common():
            print(f"  {code}: {n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
