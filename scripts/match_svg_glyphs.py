#!/usr/bin/env python3
"""
Work out which font code each glyph of an SVG sprite stands for.

pravenc.ru draws some words from an SVG sprite instead of a font. The scraper then only
gets glyph numbers, which are positions in that version of the sprite. This script compares
the outlines in the sprite with those in the font and records the result in
data/char-maps/svg_glyph_codes.json, as {font ID: {sprite version: {glyph: font code}}},
where convert_church_slavonic_to_unicode.py looks them up.

With no arguments it handles every sprite version that is named in articles/ but not in
that file yet. It needs the fonts (run download_legacy_fonts.py first) and fontTools.
"""

import argparse
import collections
import json
import re
import sys
from pathlib import Path

import requests

from _paths import ARTICLES_DIR, FONTS_DIR, SVG_GLYPH_CODES_FILE, legacy_font_mapping
from convert_church_slavonic_to_unicode import FONTS
from download_legacy_fonts import HEADERS

FONT_FILES = {
    "26062": "HRTimes97", "26150": "TransRoman", "26310": "Sanskrit1", "2712331": "Hebraica",
    "26088": "ShalomOldStyle", "26094": "SyriacEstrangelo", "26272": "ArabicNaskh",
    "26110": "GeezTimes", "26056": "CopticLegacy", "26044": "Glagol",
}
SPRITE_URL = "https://pravenc.ru/images/webfonts/legacy-glyphs-{}-{}.svg"
MARKER_RE = re.compile(r'data-font-id="(\d+)" data-sprite="([0-9a-f]+)"')
TOLERANCE = 6       # largest difference between two outlines taken as equal, in 1/1000 em


def measure(recording, scale):
    """Bounding box, size and center of an outline, or None if it is empty."""
    from fontTools.pens.areaPen import AreaPen
    from fontTools.pens.boundsPen import ControlBoundsPen
    bounds, area = ControlBoundsPen(None), AreaPen(None)
    recording.replay(bounds)
    recording.replay(area)
    if not bounds.bounds:
        return None
    points = [p for _, args in recording.value for p in args if p]
    center = [sum(p[axis] for p in points) / len(points) * scale for axis in (0, 1)]
    return [x * scale for x in bounds.bounds] + [abs(area.value) ** .5 * scale] + center


def match(font_file, svg, in_sheet=()):
    """Return ({glyph: code}, [glyphs whose outline is not in the font])."""
    from fontTools.pens.recordingPen import DecomposingRecordingPen, RecordingPen
    from fontTools.svgLib.path import parse_path
    from fontTools.ttLib import TTFont
    font = TTFont(font_file)
    glyph_set, scale = font.getGlyphSet(), 1000 / font["head"].unitsPerEm
    order = {name: i for i, name in enumerate(font.getGlyphOrder())}
    in_font, index = {}, {}
    for code, name in font.getBestCmap().items():
        pen = DecomposingRecordingPen(glyph_set)
        glyph_set[name].draw(pen)
        if outline := measure(pen, scale):
            in_font[code], index[code] = outline, order[name]
    drawn = {}
    for number, path in re.findall(r'id="f\d+-g(\d+)"><path d="([^"]*)"', svg):
        pen = RecordingPen()
        if path:
            parse_path(path, pen)
            drawn[int(number)] = pen

    best = {}
    for sprite_scale in {1, scale}:     # some sprites are in font units, some in 1/1000 em
        found = {}
        for number, pen in drawn.items():
            outline = measure(pen, sprite_scale)
            if not outline:
                continue
            ranked = sorted((max(abs(a - b) for a, b in zip(outline[:5], other[:5])), code)
                            for code, other in in_font.items())
            if ranked[0][0] < TOLERANCE:
                found[number] = (outline, [c for d, c in ranked if d < ranked[0][0] + .5])
        if len(found) > len(best):
            best = found
    # Codes with identical outlines: prefer one the mapping sheet has, then the one in the
    # same place as its neighbors.
    shifts = collections.Counter(index[c] - n for n, (_, codes) in best.items() for c in codes)
    shift = shifts.most_common(1)[0][0] if shifts else 0
    result = {}
    for number, (outline, codes) in best.items():
        code = min(codes, key=lambda c: (f"{c:04X}" not in in_sheet, index[c] - number != shift, abs(in_font[c][5] - outline[5])
                                         + abs(in_font[c][6] - outline[6])))
        result[str(number)] = f"{code:04X}"
    return result, sorted(n for n in drawn if n not in best)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Match the glyphs of the site's SVG sprites to font codes")
    parser.add_argument("sprites", nargs="*", metavar="FONT_ID-VERSION",
                        help="Sprites to match, e.g. 26150-808619a37c08 (default: new ones named in articles/)")
    args = parser.parse_args(argv)
    try:
        import fontTools  # noqa: F401
    except ImportError:
        print("Error: fontTools is not installed (pip install -r requirements.txt)", file=sys.stderr)
        return 1

    known = json.loads(SVG_GLYPH_CODES_FILE.read_text(encoding="utf-8"))
    if args.sprites:
        wanted = [tuple(s.split("-", 1)) for s in args.sprites]
    else:
        wanted = sorted({m for p in ARTICLES_DIR.glob("*.md") for m in MARKER_RE.findall(p.read_text(encoding="utf-8"))})
        wanted = [(font_id, version) for font_id, version in wanted if version not in known.get(font_id, {})]
    if not wanted:
        print("No new sprites")
        return 0

    status = 0
    for font_id, version in wanted:
        files = sorted(FONTS_DIR.glob(f"Pravenc{FONT_FILES.get(font_id, '?')}-*.ttf"), key=lambda p: p.stat().st_mtime)
        if not files:
            print(f"Error: no font file for {font_id} in {FONTS_DIR}; run download_legacy_fonts.py", file=sys.stderr)
            status = 1
            continue
        sprite = FONTS_DIR / Path(SPRITE_URL.format(font_id, version)).name
        if not sprite.exists():
            response = requests.get(SPRITE_URL.format(font_id, version), headers=HEADERS, timeout=30)
            response.raise_for_status()
            sprite.write_bytes(response.content)
        in_sheet = json.loads(legacy_font_mapping(FONTS[font_id][0]).read_text(encoding="utf-8"))
        codes, unmatched = match(files[-1], sprite.read_text(encoding="utf-8"), in_sheet)
        if not codes:
            print(f"Error: nothing in {sprite.name} matches {files[-1].name}", file=sys.stderr)
            status = 1
            continue
        known.setdefault(font_id, {})[version] = codes
        print(f"{sprite.name}: {len(codes)} glyphs matched to {files[-1].name}")
        if unmatched:
            print(f"  not in the font: {', '.join(map(str, unmatched))}")
    SVG_GLYPH_CODES_FILE.write_text(json.dumps(known, indent=1) + "\n", encoding="utf-8")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
