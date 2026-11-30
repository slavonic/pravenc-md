#!/usr/bin/env python3
"""
Build a JSON code-point mapping for a legacy PUA font from a hand-edited spreadsheet.

The spreadsheet (.ods) has a header row and two columns: the font's code point
("E0CF") and its Unicode equivalent as one or more space-separated "U+XXXX" values
("U+041F", or "U+2DE3 U+0487" for a sequence). The JSON written maps each code point
to the resulting string, which is what convert_church_slavonic_to_unicode.py reads.

Uses only the standard library, so no spreadsheet package is needed.
"""

import argparse
import json
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
import zipfile

from _paths import KIPRIAN_PUA_MAPPING_FILE, KIPRIAN_PUA_SHEET

TABLE = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
TEXT = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"


def read_ods_rows(path):
    """Yield each row of the first sheet as a list of cell strings."""
    root = ET.fromstring(zipfile.ZipFile(path).read("content.xml"))
    sheet = root.find(f".//{{{TABLE}}}table")
    for row in sheet.iter(f"{{{TABLE}}}table-row"):
        cells = []
        for cell in row.findall(f"{{{TABLE}}}table-cell"):
            repeat = int(cell.get(f"{{{TABLE}}}number-columns-repeated", "1"))
            value = "\n".join("".join(p.itertext()) for p in cell.findall(f"{{{TEXT}}}p"))
            cells.extend([value] * min(repeat, 4))  # trailing empty cells repeat ~1000 times
        yield cells


def build_mapping(path):
    mapping, errors = {}, []
    for n, cells in enumerate(read_ods_rows(path), 1):
        key = (cells[0] if cells else "").strip().upper()
        value = (cells[1] if len(cells) > 1 else "").strip()
        if n == 1 or not key:
            continue  # header row, or a blank row
        if not re.fullmatch(r"[0-9A-F]{4,5}", key):
            errors.append(f"row {n}: bad code point {key!r}")
            continue
        if key in mapping:
            errors.append(f"row {n}: duplicate code point {key}")
            continue
        tokens = value.split()
        bad = [t for t in tokens if not re.fullmatch(r"U\+[0-9A-Fa-f]{4,6}", t)]
        if not tokens or bad:
            errors.append(f"row {n}: {key}: expected U+XXXX values, got {value!r}")
            continue
        mapping[key] = "".join(chr(int(t[2:], 16)) for t in tokens)
    return dict(sorted(mapping.items())), errors


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Build a PUA font mapping JSON from a spreadsheet")
    parser.add_argument("sheet", nargs="?", default=str(KIPRIAN_PUA_SHEET),
                        help="Source spreadsheet (default: data/char-maps/kiprian_pua_map.ods)")
    parser.add_argument("--out", default=str(KIPRIAN_PUA_MAPPING_FILE),
                        help="JSON file to write (default: data/kiprian_pua.json)")
    args = parser.parse_args(argv)

    mapping, errors = build_mapping(args.sheet)
    for e in errors:
        print(f"Error: {e}", file=sys.stderr)
    if errors:
        return 1

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(mapping, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print(f"Wrote {len(mapping)} mappings to {args.out}")

    # Point out targets outside the scripts one would expect, so typos are easy to spot.
    for key, value in mapping.items():
        names = [unicodedata.name(c, f"U+{ord(c):04X}") for c in value]
        if any(n.startswith(("GEORGIAN", "LATIN", "GREEK", "ARMENIAN")) for n in names):
            print(f"  check {key}: {' + '.join(names)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
