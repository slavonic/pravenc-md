#!/usr/bin/env python3
"""
Build a JSON code-point mapping for a legacy PUA font from a hand-edited spreadsheet.

The spreadsheet (.ods) has a header row. Its first column is the font's code point
("E0CF"), or several space-separated ones ("F0CA F0F1") that together make one character;
such a sequence takes precedence over the rows for its parts. The character it stands for
is read from:

- the "Result" column, if the sheet has one. It holds the character itself: normally a
  formula that follows the Unicode column, or a correction typed over it. If it is empty,
  as in a row added by hand, the Unicode column is used.
- otherwise the second column, as one or more space-separated "U+XXXX" values ("U+041F",
  or "U+2DE3 U+0487" for a sequence), as in the Kiprian sheet.

Rows with no character are skipped and listed, as are rows where the two columns differ.
The JSON written maps each code point (or sequence) to the resulting string, which is what
convert_church_slavonic_to_unicode.py reads.

Uses only the standard library, so no spreadsheet package is needed.
"""

import argparse
import json
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
import zipfile

from _paths import (KIPRIAN_PUA_MAPPING_FILE, KIPRIAN_PUA_SHEET, LEGACY_FONT_NAMES,
                    legacy_font_mapping, legacy_font_sheet)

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
            cells.extend([value] * min(repeat, 16))  # trailing empty cells repeat ~1000 times
        yield cells


def build_mapping(path):
    """Return (mapping, errors, codes with no character, [(code, Unicode, Result)] that differ)."""
    mapping, errors, blank, corrected = {}, [], [], []
    result_col = None
    for n, cells in enumerate(read_ods_rows(path), 1):
        if n == 1:
            result_col = cells.index("Result") if "Result" in cells else None
            continue
        key = " ".join((cells[0] if cells else "").upper().split())
        if not key:
            continue
        if not re.fullmatch(r"[0-9A-F]{4,5}( [0-9A-F]{4,5})*", key):
            errors.append(f"row {n}: bad code point {key!r}")
            continue
        if key in mapping or key in blank:
            errors.append(f"row {n}: duplicate code point {key}")
            continue
        tokens = (cells[1] if len(cells) > 1 else "").split()
        bad = [t for t in tokens if not re.fullmatch(r"U\+[0-9A-Fa-f]{4,6}", t)]
        if bad:
            errors.append(f"row {n}: {key}: expected U+XXXX values, got {cells[1]!r}")
            continue
        value = "".join(chr(int(t[2:], 16)) for t in tokens)
        if result_col is not None:
            result = cells[result_col].strip() if len(cells) > result_col else ""
            if re.match(r"(#|Err:)", result) and result != value:
                errors.append(f"row {n}: {key}: the Result cell shows an error, {result!r}")
                continue
            if value and not result:
                result = value      # a row added by hand, without the Result formula
            if result != value:
                corrected.append((key, value, result))
            value = result
        if value:
            mapping[key] = value
        else:
            blank.append(key)
    return dict(sorted(mapping.items())), errors, blank, corrected


def build(sheet, out) -> bool:
    mapping, errors, blank, corrected = build_mapping(sheet)
    for e in errors:
        print(f"Error: {sheet}: {e}", file=sys.stderr)
    if errors:
        return False
    with open(out, "w", encoding="utf-8") as f:
        json.dump(mapping, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print(f"Wrote {len(mapping)} mappings to {out}")
    if blank:
        print(f"  skipped {len(blank)} rows with no character: {', '.join(blank)}")
    for key, value, result in corrected:
        print(f"  {key}: using {result} from the Result column, not {value or '(blank)'}")
    return True


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Build a PUA font mapping JSON from a spreadsheet")
    parser.add_argument("sheet", nargs="?", default=str(KIPRIAN_PUA_SHEET),
                        help="Source spreadsheet (default: data/char-maps/kiprian_pua_map.ods)")
    parser.add_argument("--out", default=str(KIPRIAN_PUA_MAPPING_FILE),
                        help="JSON file to write (default: data/kiprian_pua.json)")
    parser.add_argument("--all", action="store_true",
                        help="Build data/<name>.json from every data/char-maps/<name>_map.ods the converter uses")
    args = parser.parse_args(argv)

    if args.all:
        jobs = [(KIPRIAN_PUA_SHEET, KIPRIAN_PUA_MAPPING_FILE)]
        jobs += [(legacy_font_sheet(n), legacy_font_mapping(n)) for n in LEGACY_FONT_NAMES]
        return 0 if all([build(*job) for job in jobs]) else 1
    if not build(args.sheet, args.out):
        return 1

    # Point out targets outside the scripts one would expect, so typos are easy to spot.
    with open(args.out, encoding="utf-8") as f:
        mapping = json.load(f)
    for key, value in mapping.items():
        names = [unicodedata.name(c, f"U+{ord(c):04X}") for c in value]
        if any(n.startswith(("GEORGIAN", "LATIN", "GREEK", "ARMENIAN")) for n in names):
            print(f"  check {key}: {' + '.join(names)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
