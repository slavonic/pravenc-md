#!/usr/bin/env python3
"""
Download the legacy fonts pravenc.ru uses for non-Cyrillic scripts, for building mappings.

Reads the site's legacy-font stylesheet, downloads every .woff it names into
data/char-maps/fonts/, and saves a .ttf copy of each, which LibreOffice and font viewers
can install, so the glyphs can be seen beside their code points while filling in a
mapping sheet. The fonts are third-party and are not committed (see .gitignore).

With --sprites, it also downloads the SVG glyph sprites that some pages draw words from.
Their URLs only appear in article pages, so pass the HTML files to look in.
"""

import argparse
import re
import sys
import time
from pathlib import Path
from urllib.parse import urljoin

import requests

from _paths import FONTS_DIR

STYLESHEET = "https://pravenc.ru/images/webfonts/legacy-ttf-v8-minor.css"
HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) pravenc-md font download"}


def fetch(url, dest, delay):
    resp = requests.get(url, headers=HEADERS, timeout=30)
    resp.raise_for_status()
    dest.write_bytes(resp.content)
    print(f"  {dest.name} ({len(resp.content)} bytes)")
    time.sleep(delay)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Download pravenc.ru's legacy fonts")
    parser.add_argument("--out-dir", type=Path, default=FONTS_DIR, help="Where to save the fonts")
    parser.add_argument("--sprites", nargs="*", type=Path, default=[], metavar="HTML",
                        help="Article HTML files to collect SVG glyph sprite URLs from")
    parser.add_argument("--delay", type=float, default=1.0, help="Pause between requests (default: 1 s)")
    args = parser.parse_args(argv)
    args.out_dir.mkdir(parents=True, exist_ok=True)

    css = requests.get(STYLESHEET, headers=HEADERS, timeout=30)
    css.raise_for_status()
    names = sorted(set(re.findall(r'url\("([^"]+\.woff2?)"\)', css.text)))
    print(f"{len(names)} fonts in {STYLESHEET}")
    for name in names:
        fetch(urljoin(STYLESHEET, name), args.out_dir / Path(name).name, args.delay)

    sprites = sorted({m for p in args.sprites
                      for m in re.findall(r'/images/webfonts/legacy-glyphs-\d+-[0-9a-f]+\.svg',
                                          p.read_text(encoding="utf-8", errors="replace"))})
    if sprites:
        print(f"{len(sprites)} glyph sprites")
        for path in sprites:
            fetch(urljoin("https://pravenc.ru", path), args.out_dir / Path(path).name, args.delay)

    try:
        from fontTools.ttLib import TTFont
    except ImportError:
        print("fontTools is not installed, so no .ttf copies were made (pip install fonttools)",
              file=sys.stderr)
        return 0
    for woff in sorted(args.out_dir.glob("*.woff")):
        font = TTFont(woff)
        font.flavor = None
        font.save(woff.with_suffix(".ttf"))
    print("Saved .ttf copies")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
