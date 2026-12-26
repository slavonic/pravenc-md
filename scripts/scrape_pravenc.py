#!/usr/bin/env python3
import argparse
import datetime as dt
import html as html_lib
import re
import sys
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from markdownify import markdownify as md
import yaml

from _paths import ARTICLES_DIR


def sanitize_filename(text: str) -> str:
    text = text.strip().lower()
    text = re.sub(r"\s+", "-", text)
    text = re.sub(r"[^a-z0-9\-._]", "", text)
    text = re.sub(r"-+", "-", text)
    return text[:120] or "article"


def url_to_basename(url: str) -> str:
    m = re.search(r"/(\d+)(?:\.html)?$", url)
    if m:
        return m.group(1)
    last = url.rstrip("/").split("/")[-1]
    last = last.split("?")[0]
    last = last.replace(".html", "")
    return sanitize_filename(last)


def fetch_html(url: str) -> str:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        )
    }
    resp = requests.get(url, headers=headers, timeout=30)
    resp.encoding = resp.apparent_encoding or resp.encoding
    resp.raise_for_status()
    return resp.text


def process_content_with_references(content_el: BeautifulSoup, base_url: str) -> str:
    """Process content element and convert reference divs to headings in place."""
    # First, convert the main content to Markdown to find existing heading levels
    main_content = content_el.find_all(['h1', 'h2', 'h3', 'h4', 'h5', 'h6'])
    
    # Find existing heading levels in the content
    heading_levels = []
    for element in main_content:
        if element.name and element.name.startswith('h') and element.name[1:].isdigit():
            level = int(element.name[1:])
            heading_levels.append(level)
    
    # Determine reference heading level (one below the highest existing heading)
    # If there are headings, use one level below the minimum; otherwise use h1
    if heading_levels:
        reference_level = min(heading_levels) + 1
        # Don't go beyond h6
        reference_level = min(reference_level, 6)
    else:
        reference_level = 1
    reference_prefix = '#' * reference_level
    
    # Find all reference divs in the content (they might be nested)
    reference_divs = content_el.find_all('div', class_='reference')
    
    # Process content and build Markdown sections
    markdown_parts = []
    
    for child in content_el.children:
        if hasattr(child, 'name') and child.name == 'div' and child.get('class') and 'content' in child.get('class'):
            # Skip Содержание (Table of Contents) sections
            continue
        elif hasattr(child, 'name') and child.name == 'div' and child.get_text(strip=True).startswith('Содержание'):
            # Skip any div that starts with "Содержание"
            continue
        elif hasattr(child, 'name') and child.name == 'div' and child.get('class') and 'toc' in child.get('class'):
            # Skip Table of Contents div
            continue
        elif hasattr(child, 'name') and child.name == 'h1' and child.get('class') and 'article_title' in child.get('class'):
            # Skip the main article title (it's already in metadata)
            continue
        elif hasattr(child, 'name') and child.name == 'div' and not child.get('class'):
            # This is likely the main content div - process it specially to handle nested references
            process_nested_content(child, reference_divs, reference_prefix, base_url, markdown_parts)
        else:
            # Regular content - convert to Markdown
            if hasattr(child, 'name') and child.name:
                child_md = md(
                    str(child),
                    heading_style="ATX",
                    convert=['br', 'p', 'a', 'img', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'li', 'strong', 'em', 'blockquote', 'code', 'pre'],
                    bullets="-",
                ).strip()
                if child_md:
                    markdown_parts.append(child_md)
            elif str(child).strip():
                # Handle text nodes
                text_content = str(child).strip()
                if text_content:
                    markdown_parts.append(text_content)
    
    # Join all Markdown parts
    content_md = '\n\n'.join(markdown_parts).strip()
    
    return content_md


def process_nested_content(content_div: BeautifulSoup, reference_divs: list, reference_prefix: str, base_url: str, markdown_parts: list) -> None:
    """Process a content div that may contain nested reference divs."""
    # Process content section by section
    current_section = []
    
    for element in content_div.children:
        if hasattr(element, 'name') and element.name == 'div' and element.get('class') and 'reference' in element.get('class'):
            # This is a direct reference div - add current section and then the reference
            if current_section:
                section_html = ''.join(current_section)
                section_md = md(
                    section_html,
                    heading_style="ATX",
                    convert=['br', 'p', 'a', 'img', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'li', 'strong', 'em', 'blockquote', 'code', 'pre'],
                    bullets="-",
                ).strip()
                if section_md:
                    markdown_parts.append(section_md)
                current_section = []
            
            # Add the reference with appropriate heading
            absolutize_urls(element, base_url)
            
            # Detect literature type and remove abbreviation
            ref_text = element.get_text(strip=True)
            heading_text = "Литература"  # default
            
            if ref_text.startswith("Соч.:"):
                heading_text = "Сочинения"
                # Remove the abbreviation from the content
                element_copy = BeautifulSoup(str(element), 'html.parser')
                # Find and remove text nodes that start with "Соч.:"
                for text_node in element_copy.find_all(string=True):
                    if text_node.strip().startswith("Соч.:"):
                        text_node.replace_with(text_node.strip()[5:])  # Remove "Соч.:"
                ref_md = md(
                    str(element_copy),
                    heading_style="ATX",
                    convert=['br', 'p', 'a', 'img', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'li', 'strong', 'em', 'blockquote', 'code', 'pre'],
                    bullets="-",
                ).strip()
            elif ref_text.startswith("Ист.:"):
                heading_text = "Источники"
                # Remove the abbreviation from the content
                element_copy = BeautifulSoup(str(element), 'html.parser')
                for text_node in element_copy.find_all(string=True):
                    if text_node.strip().startswith("Ист.:"):
                        text_node.replace_with(text_node.strip()[5:])  # Remove "Ист.:"
                ref_md = md(
                    str(element_copy),
                    heading_style="ATX",
                    convert=['br', 'p', 'a', 'img', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'li', 'strong', 'em', 'blockquote', 'code', 'pre'],
                    bullets="-",
                ).strip()
            elif ref_text.startswith("Лит.:"):
                heading_text = "Литература"
                # Remove the abbreviation from the content
                element_copy = BeautifulSoup(str(element), 'html.parser')
                for text_node in element_copy.find_all(string=True):
                    if text_node.strip().startswith("Лит.:"):
                        text_node.replace_with(text_node.strip()[5:])  # Remove "Лит.:"
                ref_md = md(
                    str(element_copy),
                    heading_style="ATX",
                    convert=['br', 'p', 'a', 'img', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'li', 'strong', 'em', 'blockquote', 'code', 'pre'],
                    bullets="-",
                ).strip()
            else:
                # No abbreviation found, use original content
                ref_md = md(
                    str(element),
                    heading_style="ATX",
                    convert=['br', 'p', 'a', 'img', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'li', 'strong', 'em', 'blockquote', 'code', 'pre'],
                    bullets="-",
                ).strip()
            
            markdown_parts.append(f"{reference_prefix} {heading_text}\n\n{ref_md}")
        elif hasattr(element, 'name') and element.name:
            # Check if this element contains reference divs
            refs_in_element = element.find_all('div', class_='reference')
            
            if refs_in_element:
                # This element contains references - process it specially
                # First add current section
                if current_section:
                    section_html = ''.join(current_section)
                    section_md = md(
                        section_html,
                        heading_style="ATX",
                        convert=['br', 'p', 'a', 'img', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'li', 'strong', 'em', 'blockquote', 'code', 'pre'],
                        bullets="-",
                    ).strip()
                    if section_md:
                        markdown_parts.append(section_md)
                    current_section = []
                
                # Process the element with references
                process_element_with_references(element, refs_in_element, reference_prefix, base_url, markdown_parts)
            else:
                # Regular content - add to current section
                current_section.append(str(element))
        elif str(element).strip():
            current_section.append(str(element))
    
    # Add any remaining content
    if current_section:
        section_html = ''.join(current_section)
        section_md = md(
            section_html,
            heading_style="ATX",
            convert=['br', 'p', 'a', 'img', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'li', 'strong', 'em', 'blockquote', 'code', 'pre'],
            bullets="-",
        ).strip()
        if section_md:
            markdown_parts.append(section_md)


def process_element_with_references(element: BeautifulSoup, reference_divs: list, reference_prefix: str, base_url: str, markdown_parts: list) -> None:
    """Process an element that contains reference divs."""
    # Process the element content section by section
    current_section = []
    
    for child in element.children:
        if hasattr(child, 'name') and child.name == 'div' and child.get('class') and 'reference' in child.get('class'):
            # This is a reference div - add current section and then the reference
            if current_section:
                section_html = ''.join(current_section)
                section_md = md(
                    section_html,
                    heading_style="ATX",
                    convert=['br', 'p', 'a', 'img', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'li', 'strong', 'em', 'blockquote', 'code', 'pre'],
                    bullets="-",
                ).strip()
                if section_md:
                    markdown_parts.append(section_md)
                current_section = []
            
            # Add the reference with appropriate heading
            absolutize_urls(child, base_url)
            
            # Detect literature type and remove abbreviation
            ref_text = child.get_text(strip=True)
            heading_text = "Литература"  # default
            
            if ref_text.startswith("Соч.:"):
                heading_text = "Сочинения"
                # Remove the abbreviation from the content
                child_copy = BeautifulSoup(str(child), 'html.parser')
                # Find and remove text nodes that start with "Соч.:"
                for text_node in child_copy.find_all(string=True):
                    if text_node.strip().startswith("Соч.:"):
                        text_node.replace_with(text_node.strip()[5:])  # Remove "Соч.:"
                ref_md = md(
                    str(child_copy),
                    heading_style="ATX",
                    convert=['br', 'p', 'a', 'img', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'li', 'strong', 'em', 'blockquote', 'code', 'pre'],
                    bullets="-",
                ).strip()
            elif ref_text.startswith("Ист.:"):
                heading_text = "Источники"
                # Remove the abbreviation from the content
                child_copy = BeautifulSoup(str(child), 'html.parser')
                for text_node in child_copy.find_all(string=True):
                    if text_node.strip().startswith("Ист.:"):
                        text_node.replace_with(text_node.strip()[5:])  # Remove "Ист.:"
                ref_md = md(
                    str(child_copy),
                    heading_style="ATX",
                    convert=['br', 'p', 'a', 'img', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'li', 'strong', 'em', 'blockquote', 'code', 'pre'],
                    bullets="-",
                ).strip()
            elif ref_text.startswith("Лит.:"):
                heading_text = "Литература"
                # Remove the abbreviation from the content
                child_copy = BeautifulSoup(str(child), 'html.parser')
                for text_node in child_copy.find_all(string=True):
                    if text_node.strip().startswith("Лит.:"):
                        text_node.replace_with(text_node.strip()[5:])  # Remove "Лит.:"
                ref_md = md(
                    str(child_copy),
                    heading_style="ATX",
                    convert=['br', 'p', 'a', 'img', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'li', 'strong', 'em', 'blockquote', 'code', 'pre'],
                    bullets="-",
                ).strip()
            else:
                # No abbreviation found, use original content
                ref_md = md(
                    str(child),
                    heading_style="ATX",
                    convert=['br', 'p', 'a', 'img', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'li', 'strong', 'em', 'blockquote', 'code', 'pre'],
                    bullets="-",
                ).strip()
            
            markdown_parts.append(f"{reference_prefix} {heading_text}\n\n{ref_md}")
        else:
            # Regular content - add to current section
            if hasattr(child, 'name') and child.name:
                current_section.append(str(child))
            elif str(child).strip():
                current_section.append(str(child))
    
    # Add any remaining content
    if current_section:
        section_html = ''.join(current_section)
        section_md = md(
            section_html,
            heading_style="ATX",
            convert=['br', 'p', 'a', 'img', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'li', 'strong', 'em', 'blockquote', 'code', 'pre'],
            bullets="-",
        ).strip()
        if section_md:
            markdown_parts.append(section_md)


def absolutize_urls(element: BeautifulSoup, base_url: str) -> None:
    # Convert <a href> and <img src> (and common media) to absolute URLs
    for tag in element.find_all(["a", "img", "source", "audio", "video"]):
        if tag.name == "a" and tag.has_attr("href"):
            absolute_url = urljoin(base_url, tag.get("href"))
            # Wrap URLs with spaces in angle brackets for proper Markdown
            if " " in absolute_url:
                tag["href"] = f"<{absolute_url}>"
            else:
                tag["href"] = absolute_url
        elif tag.name in ("img", "source") and tag.has_attr("src"):
            absolute_url = urljoin(base_url, tag.get("src"))
            if " " in absolute_url:
                tag["src"] = f"<{absolute_url}>"
            else:
                tag["src"] = absolute_url
        elif tag.name in ("audio", "video"):
            if tag.has_attr("src"):
                absolute_url = urljoin(base_url, tag.get("src"))
                if " " in absolute_url:
                    tag["src"] = f"<{absolute_url}>"
                else:
                    tag["src"] = absolute_url
            for src in tag.find_all("source"):
                if src.has_attr("src"):
                    absolute_url = urljoin(base_url, src.get("src"))
                    if " " in absolute_url:
                        src["src"] = f"<{absolute_url}>"
                    else:
                        src["src"] = absolute_url


LEGACY_TOKEN = "QQLEGACYFONT{}QQ"
LEGACY_TOKEN_RE = re.compile(r"QQLEGACYFONT(\d+)QQ")


def protect_legacy_fonts(content_el: BeautifulSoup) -> list:
    """Replace legacy-font runs with inert placeholder tokens before Markdown conversion.

    The site renders non-Cyrillic scripts (Church Slavonic, Hebrew, Syriac, ...) in legacy
    fonts: the text is the font's own byte codes, either shifted into the Private Use Area
    (U+E0xx for Kiprian, U+F0xx for most others) or left as plain ASCII. Which script it
    is can only be told from the element's data-font-id, which markdownify would discard,
    and markdownify would also escape ASCII payloads. So each run is swapped for a token
    here and restored as a marker span by restore_legacy_fonts().

    Returns the list of marker spans, indexed by token number.
    """
    markers = []
    # Only outer elements carry data-font-id; inner *-ink glyph spans are taken with them.
    for el in content_el.find_all(attrs={"data-font-id": True}):
        classes = el.get("class") or []
        if not any(c.startswith("cs-") for c in classes):
            continue
        font_id = el["data-font-id"]
        if el.name == "svg":
            # Drawn from an SVG glyph sprite: no character codes, only positions in the sprite.
            # They mean nothing without the sprite's version, which is in its file name.
            glyphs = [m.group(1) for use in el.find_all("use")
                      if (m := re.search(r"-g(\d+)$", use.get("href") or use.get("xlink:href") or ""))]
            sprite = re.search(r"legacy-glyphs-\d+-([0-9a-f]+)\.svg", str(el))
            version = f'data-sprite="{sprite.group(1)}" ' if sprite else ""
            marker = (f'<span class="legacy-glyphs" data-font-id="{font_id}" {version}'
                      f'data-glyphs="{" ".join(glyphs)}"></span>')
        else:
            text = el.get_text()
            if "cs-kiprian-text" not in classes and "cs-legacy-ttf" not in classes:
                # Ink boxes position each glyph absolutely; the padding around them is not text.
                text = text.strip()
            marker = (f'<span class="legacy-font" data-font-id="{font_id}">'
                      f'{html_lib.escape(text, quote=False)}</span>')
        el.replace_with(LEGACY_TOKEN.format(len(markers)))
        markers.append(marker)
    return markers


def restore_legacy_fonts(text: str, markers: list) -> str:
    return LEGACY_TOKEN_RE.sub(lambda m: markers[int(m.group(1))], text)


# A line holding nothing but "-" or "=", right below a line of text.
STRAY_UNDERLINE_RE = re.compile(r"(?<=[^ \t\n])[ \t]*\n {0,3}(-+|=+)[ \t]*$", re.MULTILINE)


def join_stray_underlines(text: str) -> str:
    """Move a dash or equals sign that stands alone on a line to the end of the line above.

    The site breaks lines in mid-sentence, sometimes on both sides of a dash. Markdown reads
    such a line as a heading underline and turns the whole paragraph above it into a heading.
    Real headings are written with "#", so nothing legitimate is lost.
    """
    return STRAY_UNDERLINE_RE.sub(r" \1", text)


def extract_fields(html: str, base_url: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")

    title_el = soup.select_one("h1.article_title[itemprop=title]")
    author_els = soup.select("div.author")  # Get all author divs
    content_el = soup.select_one("div.article_text")
    info_el = soup.select_one("div.info")

    if content_el is None:
        raise ValueError("Could not find div.article_text in the page")

    # Make URLs absolute inside the content block before converting to Markdown
    absolutize_urls(content_el, base_url)
    legacy_markers = protect_legacy_fonts(content_el)

    article_title = title_el.get_text(strip=True) if title_el else ""
    
    # Extract all author names, remove duplicates, and join with commas
    all_authors = []
    for author_el in author_els:
        author_text = author_el.get_text(strip=True)
        if author_text:
            # Split by comma in case multiple authors are in one div
            individual_authors = [a.strip() for a in author_text.split(',')]
            all_authors.extend(individual_authors)
    
    # Remove duplicates while preserving order
    seen_authors = set()
    unique_authors = []
    for author in all_authors:
        if author and author not in seen_authors:
            unique_authors.append(author)
            seen_authors.add(author)
    
    author_html = ", ".join(unique_authors)

    # Extract volume and page numbers from div.info
    volume = ""
    page_numbers = ""
    
    if info_el:
        # Find volume number in <a> tag
        volume_link = info_el.find("a")
        if volume_link:
            volume = volume_link.get_text(strip=True)
        
        # Find page numbers in format "С. [numbers]"
        info_text = info_el.get_text()
        page_match = re.search(r"С\.\s*([0-9,\s\-]+)", info_text)
        if page_match:
            page_numbers = page_match.group(1).strip()

    # Process content with references in place
    content_md = process_content_with_references(content_el, base_url)
    content_md = restore_legacy_fonts(content_md, legacy_markers)
    content_md = join_stray_underlines(content_md)

    return {
        "article_title": article_title,
        "author_html": author_html,
        "volume": volume,
        "page_numbers": page_numbers,
        "content_md": content_md,
    }


def build_front_matter(article_title: str, author_html: str, volume: str, page_numbers: str, source_url: str) -> str:
    author_text = BeautifulSoup(author_html, "html.parser").get_text(" ", strip=True) if author_html else ""

    data = {
        "article_title": article_title or None,
        "author": author_text or None,
        "volume": volume or None,
        "page_numbers": page_numbers or None,
        "source_url": source_url,
        "downloaded_at": dt.datetime.utcnow().replace(microsecond=0).isoformat() + "Z",
    }

    data = {k: v for k, v in data.items() if v not in (None, "")}
    yaml_str = yaml.safe_dump(data, allow_unicode=True, sort_keys=False).rstrip()
    return f"---\n{yaml_str}\n---\n"


def save_markdown(output_dir: Path, base_name: str, front_matter: str, content_md: str) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    out_path = output_dir / f"{base_name}.md"
    with out_path.open("w", encoding="utf-8") as f:
        f.write(front_matter)
        f.write("\n")
        f.write(content_md)
        f.write("\n")
    return out_path




def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Download and convert a Pravenc article to Markdown with YAML front matter")
    parser.add_argument("url", nargs="?", default="https://pravenc.ru/text/62806.html", help="Article URL to download")
    parser.add_argument("--out-dir", default=str(ARTICLES_DIR), help="Directory to save the Markdown file")
    parser.add_argument("--raw", action="store_true",
                        help="Keep text set in the site's legacy fonts as marker spans instead of converting it to Unicode")
    args = parser.parse_args(argv)

    # Single article download
    url = args.url
    try:
        html = fetch_html(url)
        fields = extract_fields(html, base_url=url)
        front_matter = build_front_matter(
            article_title=fields["article_title"],
            author_html=fields["author_html"],
            volume=fields["volume"],
            page_numbers=fields["page_numbers"],
            source_url=url,
        )
        base_name = url_to_basename(url)
        out_path = save_markdown(Path(args.out_dir), base_name, front_matter, fields["content_md"])
        print(str(out_path))
        if not args.raw:
            from convert_church_slavonic_to_unicode import convert_files
            convert_files([out_path])
        return 0
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
