#!/usr/bin/env python3
"""
Shared repository paths, so the scripts can be run from any working directory.
"""

from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent

ARTICLES_DIR = REPO_ROOT / "articles"
DATA_DIR = REPO_ROOT / "data"
CHAR_MAPS_DIR = DATA_DIR / "char-maps"

ARTICLE_URLS_FILE = REPO_ROOT / "article_urls.txt"
CU_MAPPING_FILE = DATA_DIR / "cu.json"
KIPRIAN_PUA_SHEET = CHAR_MAPS_DIR / "kiprian_pua_map.ods"
KIPRIAN_PUA_MAPPING_FILE = DATA_DIR / "kiprian_pua.json"
FONTS_DIR = CHAR_MAPS_DIR / "fonts"
SVG_GLYPH_CODES_FILE = CHAR_MAPS_DIR / "svg_glyph_codes.json"
UNMAPPED_CODES_FILE = DATA_DIR / "unmapped_codes.txt"
RTL_PHRASE_ORDER_FILE = CHAR_MAPS_DIR / "rtl_phrase_order.json"

# Fonts whose sheet is data/char-maps/<name>_map.ods and whose built mapping is data/<name>.json
LEGACY_FONT_NAMES = ("hrtimes97", "transroman", "sanskrit", "hebraica", "shalom", "syriac",
                     "arabic", "geez", "coptic", "glagol")


def legacy_font_sheet(name):
    return CHAR_MAPS_DIR / f"{name}_map.ods"


def legacy_font_mapping(name):
    return DATA_DIR / f"{name}.json"
