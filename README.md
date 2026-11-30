# pravenc-md

*Православная энциклопедия* (*Orthodox Encyclopedia*) articles in Markdown format.

This repository contains the articles published in the [electronic version of the Orthodox Encyclopedia](https://pravenc.ru/) converted to Markdown, together with the scripts used to produce them. It is intended for purposes of search, querying, and machine learning.

## Repository layout

| Path | Contents |
| --- | --- |
| [articles/](articles/) | The converted articles, one Markdown file per article. |
| [scripts/](scripts/) | All Python scripts (scraping pipeline and Church Slavonic / Syriac utilities). |
| [data/](data/) | The character mapping used by the converters, plus a stylesheet and example page. |
| [data/char-maps/](data/char-maps/) | Working files for building character mappings: extracted code lists and the HTML mapping sheets. |
| [.github/workflows/](.github/workflows/) | CI: emits a manifest of changed articles on each release tag. |

## Article format

Each file is Markdown with YAML front matter:

```yaml
---
article_title: АВКСЕНТИЙ
author: П. Б. Михайлов
volume: '1'
page_numbers: '143'
source_url: https://pravenc.ru/text/62806.html
downloaded_at: '2026-07-27T17:51:24Z'
---
```

The body preserves the article's headings (Источники, Литература, and so on), cross-references as links to `pravenc.ru`, and footnote-style references. Church Slavonic passages appear as `<span class="cu">…</span>` once converted (see [Church Slavonic text](#church-slavonic-text) below). Text in other non-Cyrillic scripts that the site sets in legacy fonts appears as `<span class="legacy-font" data-font-id="…">…</span>` (see [Other scripts](#other-scripts)).

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

The scripts resolve their input and output paths relative to the repository, so they can be run from any working directory.

## Workflow

Refreshing the corpus is a three-step pipeline, run in order.

### 1. Collect the article URLs

```bash
python scripts/extract_urls.py
```

This walks the encyclopedia's [article listing](https://pravenc.ru/list.html), page by page, and writes every article URL it finds to `article_urls.txt`. The number of listing pages is read from the site's own pagination block on each run, so it keeps up automatically as new articles are published; pass `--start-page` / `--end-page` to override the range, or `--output` to write elsewhere.

### 2. Download and convert the articles

```bash
python scripts/batch_scrape.py
```

This reads `article_urls.txt` and, for each URL, downloads the article and converts it to Markdown in `articles/`. **If a Markdown file for that article already exists it is skipped** (unless `--force` is given), so re-running only fetches articles that are new since the last run. Options: `--force` to re-download and overwrite existing articles, `--out-dir` for a different destination, and `--delay` to change the pause between requests (0.5 s by default — please keep a courteous delay).

`--force` applies to every URL in the input file, so to refresh only some articles, pass a file listing just those URLs. An overwritten file is fresh scraper output: any later processing, such as local article links or the Church Slavonic conversion, is lost until those steps are run again. Its `downloaded_at` value also changes, so it will appear as modified in the next [update manifest](#releases-and-update-manifests) even if the article text is the same. If a download fails, the existing file is left as it was.

To fetch a single article instead of the whole list:

```bash
python scripts/scrape_pravenc.py https://pravenc.ru/text/62806.html
```

### 3. Link the articles to each other

```bash
python scripts/link_articles.py
```

As downloaded, articles cross-reference each other by title, pointing back at the website: `[Вишну](https://pravenc.ru/text/Вишну.html)`. This step turns those into local links — `[Вишну](158922.md)` — so the corpus can be browsed and traversed offline.

The article number is not in the title URL, so each distinct title has to be looked up: its page carries a `<link rel="canonical" href="http://www.pravenc.ru/text/158922.html" />` tag naming the article. A title with no canonical tag leads to a disambiguation page or to nothing at all, and its link is left pointing at `pravenc.ru`.

Those unresolved titles are collected in `data/unresolved_links.txt`, one URL per line, ordered by how many articles link to each, so the ones worth the most effort come first. Identifying them is a manual job; feeding the results back in is not wired up yet.

Two kinds of link are deliberately left alone: the `source_url` in an article's front matter, which records where the article came from, and links from an article to itself, which arise when a title is an alias for the article containing it.

Every lookup is recorded in `data/link_cache.json`, so the run is **resumable** — interrupt it with Ctrl-C and re-run to pick up where it stopped — and a later run over freshly scraped articles only pays for titles it has not seen. Rewriting the files uses only the cache, so once the lookups are done, re-running makes no requests and changes nothing further.

Useful options:

| Option | Effect |
| --- | --- |
| `--dry-run` | Report what would change without editing any file. |
| `--limit N` | Resolve at most N new titles this run, to spread the lookups over several sessions. |
| `--resolve-only` | Fill the cache and write the unresolved list, without editing any article. |
| `--unresolved` | Where to write the list of links with no canonical tag. |
| `--allow-missing` | Also rewrite links whose target article is not in `articles/` (by default those are left alone, so no link points at a file that does not exist). |
| `--delay` | Pause between requests, 0.5 s by default. |

A file path can also be passed to process a single article. Note that the whole corpus contains tens of thousands of distinct titles, so a first full run takes hours; `--limit` and the cache exist to make that manageable.

## Releases and update manifests

Downstream consumers of the corpus generally do not want to re-read all of `articles/` after every scrape; they want to know what changed. [.github/workflows/emit-manifest.yml](.github/workflows/emit-manifest.yml) provides that.

Pushing a tag beginning with `v` triggers it:

```bash
git tag v2026.07 && git push origin v2026.07
```

The workflow diffs `articles/` between the previous `v*` tag and the new one, and writes the result to `updates/<tag>.txt`, one line per changed article in `git diff --name-status` form:

```
A	articles/153375.md
M	articles/62806.md
D	articles/150025.md
```

where `A` is added, `M` modified, and `D` deleted. On the very first tag there is no previous one to diff against, so every article is listed as added.

The file is uploaded as a build artifact named `update-manifest-<tag>`, rather than committed back to the repository. It is consumed by the separate [pravenc-rag](https://github.com/typiconman/pravenc-rag) repository, which builds a retrieval layer over these articles: it downloads the manifest and runs `pravenc-index update` to re-index only the articles that actually changed. Note that GitHub expires build artifacts after a retention period (90 days by default), so a manifest should be collected reasonably soon after the release that produced it.

## Church Slavonic text

The encyclopedia does not publish Church Slavonic as Unicode. It sets it in a legacy font, Kiprian, whose glyphs sit at the font's own byte codes, and the site has delivered those codes in three ways over time. [scripts/convert_church_slavonic_to_unicode.py](scripts/convert_church_slavonic_to_unicode.py) turns all three into Unicode wrapped in `<span class="cu">`:

| Form in the Markdown | Where it comes from |
| --- | --- |
| `<span class="legacy-font" data-font-id="26526">…</span>` | Current scrapes. The site sends `<span class="cs-kiprian-text" data-font-id="26526">` holding HTML entities in the Private Use Area (`&#xE0CF;` and so on: the font byte plus `0xE000`). The scraper keeps the font ID in a marker span. |
| Bare `U+E0xx` characters, with no span | Scrapes made before the scraper kept the marker spans, which is the current state of `articles/`. No other font on the site uses `U+E0xx`, so these runs can still be recognized. |
| `![](https://pravenc.ru/char/26526/xd1xe51/image.png)` | The site's original scheme: one image per passage, with the font bytes spelled out in the URL, as `xHH` or as a literal ASCII character (`xd1xe51` is `D1 E5 31`). |

Fonts 26526 and 26528 share the same encoding.

### The mapping

The mapping from Kiprian code points to Unicode is kept by hand in [data/char-maps/kiprian_pua_map.ods](data/char-maps/kiprian_pua_map.ods). The spreadsheet has two columns: the code point (`E0CF`) and one or more space-separated Unicode values (`U+041F`, or `U+2DE3 U+0487` for a sequence). After editing it, regenerate the JSON that the converter reads:

```bash
python scripts/build_pua_mapping.py
```

This writes [data/kiprian_pua.json](data/kiprian_pua.json). It needs no spreadsheet software, and it lists any targets outside the expected scripts, so typos are easy to spot.

[data/cu.json](data/cu.json) is the earlier, image-era mapping, keyed by URL chunk (`"x010": "ⷣ҇"`). The converter no longer reads it: decoding image URLs to bytes makes them use the same mapping as the rest. It is kept for reference.

### Converting

```bash
python scripts/convert_church_slavonic_to_unicode.py --dry-run
python scripts/convert_church_slavonic_to_unicode.py
```

With no file arguments it processes all of `articles/`. It prints how many runs of each form it converted, the marker spans it left alone because their font has no mapping yet, and any code points missing from the mapping. Those are left visible in the text as `[E0NN]`. Converted text is already wrapped in `cu` spans and is not touched again, so the script is safe to re-run, for example after a `--force` re-scrape.

[scripts/convert_div_to_span.py](scripts/convert_div_to_span.py) is a one-off fix-up from an earlier version, which rewrites `<div class="cu">` to `<span class="cu">` so the passages sit inline in the surrounding paragraph.

### Displaying the text

Church Slavonic needs a font with the required combining marks, such as [Ponomar](https://sci.ponomar.net/fonts.html). [data/church_slavonic.css](data/church_slavonic.css) styles the `.cu` spans, and [data/church_slavonic_example.html](data/church_slavonic_example.html) is a small page demonstrating the result.

## Other scripts

The site uses the same approach for other non-Cyrillic scripts. Each script is set in a legacy font, identified by the `data-font-id` attribute, and each font has its own encoding. The scraper keeps every such run as a marker span, so the original codes and the font are preserved for later conversion:

```html
<span class="legacy-font" data-font-id="26062">…</span>
```

| Font ID | Site's font | Script | Encoding |
| --- | --- | --- | --- |
| 26526, 26528 | Kiprian | Church Slavonic | `U+E000` + byte (converted, see above) |
| 26062 | PravencHRTimes97 | Hebrew | `U+F000` + byte |
| 2712331 | PravencHebraica | Hebrew | plain ASCII |
| 26088 | PravencShalomOldStyle | Hebrew | not sampled (rare) |
| 26094 | PravencSyriacEstrangelo | Syriac | `U+F000` + byte |
| 26272 | PravencArabicNaskh | Arabic | `U+F000` + byte |
| 26110 | PravencGeezTimes | Ge'ez | `U+F000` + byte |
| 26150 | PravencTransRoman | Romanized transliteration | `U+F000` + byte |
| 26056 | PravencCopticLegacy | Coptic | plain ASCII |
| 26044, 26310 | PravencGlagol, PravencSanskrit1 | Glagolitic, Sanskrit | not sampled |

The encodings were read from a sample of 60 article pages, and the fonts named in the site's stylesheet. None of these has a mapping yet, so the converter leaves their spans as they are. To add one, make a spreadsheet like the Kiprian one keyed by the font's code points, build it with `build_pua_mapping.py SHEET --out data/<name>.json`, and add the font ID to `FONT_MAPS` in the converter. Each entry in `FONT_MAPS` also names the class of the output span. A `lang` attribute is not written yet. The ASCII-encoded fonts work the same way, keyed by the ASCII code point (`0061` for `a`).

To see the glyphs while filling in a sheet, download the site's fonts:

```bash
python scripts/download_legacy_fonts.py
```

This saves each font as `.woff` and `.ttf` in `data/char-maps/fonts/`. That folder is git-ignored, because the fonts are third-party. Install the `.ttf` and set a column of the sheet in it to see each code point's glyph. The code points are the same ones the articles use: `U+F020`–`U+F0FF` for the Hebrew (HR Times 97), Syriac, Arabic, Ge'ez and transliteration fonts, and plain ASCII for Hebraica, Coptic, Shalom, Sanskrit and Glagolitic. Add `--sprites PAGE.html …` to also fetch the SVG glyph sprites those pages use.

Some words are drawn from an SVG glyph sprite instead of a font, so they have no character codes at all. The scraper keeps those as `<span class="legacy-glyphs" data-font-id="…" data-glyphs="34 60 97">`, the glyph indices in the font, which map to code points through the font's glyph order, so the font's mapping covers them too. This is common for 26150 and occasional for Syriac and Hebrew.

**Articles scraped before the marker spans were kept have lost this information.** In them, the `U+F0xx` fonts all look alike, and the ASCII-encoded ones are indistinguishable from Latin text: Hebrew `laynd` in [articles/171183.md](articles/171183.md) is an example. They need re-scraping (`batch_scrape.py --force`) before these scripts can be converted.

The image-era tools for collecting codes and building HTML mapping sheets (`extract_all_church_slavonic_codes.py`, `extract_syriac_codes.py`, `create_complete_church_slavonic_mapping.py` and `create_syriac_mapping.py`, writing to [data/char-maps/](data/char-maps/)) work on `/char/` image URLs, which the site no longer serves. They are kept for reference only. The old image codes use the same byte values as the current `U+E0xx` and `U+F0xx` forms (checked for Kiprian and Syriac), so codes collected there carry over. The Syriac sheet, however, was never filled in.

## Sigla

The encyclopedia abbreviates each article's headword to a siglum throughout the body of that same article: in КОНДАК the word is written `К.`, in АЛЕКСИЙ, ЧЕЛОВЕК БОЖИЙ it becomes `А. ч. Б.`. The effect is that an article's own subject is nearly unfindable in it by lexical search — a problem for retrieval over this corpus.

Expanding the sigla back to full words is not simply a matter of substitution: Russian is inflected, so the expansion has to carry the right grammatical case, which the abbreviation does not record. [scripts/siglum_scope.py](scripts/siglum_scope.py) measures how tractable that is before any expander is written. **It is only a reporting tool; it modifies no article.**

```bash
python scripts/siglum_scope.py
```

It reads each article's `article_title` from the front matter, derives the siglum, finds its occurrences in the body, and sorts each one by whether the case can be recovered automatically:

| Class | Meaning |
| --- | --- |
| `modifier` | An adjacent agreeing modifier fixes the case — `многострофных К.` is unambiguously genitive plural. |
| `prep` | A governing preposition fixes it — `в К.` is prepositional. |
| `standalone` | Nothing nearby settles the case; expanding would need editorial judgement. |

The first two are safely expandable. Multi-word headwords are counted separately and not classified, being the harder case.

The report gives the split between those classes, the distribution of cases and numbers, and the most siglum-dense articles, with examples in context. As an indication of scale, a 400-article sample found 2,665 single-word siglum occurrences, of which about a third were safely expandable — so an automatic expander would help, but would leave the majority untouched.

Options: `--limit N` to scan only the first N articles, `--filter SUBSTR` to restrict to matching titles, `--out FILE.jsonl` to write one row per occurrence for deeper analysis or to seed an expander, and `--samples` / `--context` to control the printed examples.

This script needs `pymorphy3` for the morphological analysis, which is in `requirements.txt` along with everything else.

## License

See [LICENSE](LICENSE). The underlying articles are © Церковно-научный центр «Православная Энциклопедия».
