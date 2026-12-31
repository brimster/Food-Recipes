#!/usr/bin/env python3
"""Convert the exported recipe HTML files (index + Recipes/*.html) to Markdown.

Handles quirks of the exporter:
  - directions duplicated as later <ol>/<p> blocks (exact-duplicate removal)
  - single steps split mid-sentence across <p> elements / <br> lines
  - manual step numbers inside <p> text (e.g. "2 Add beef...")
  - UI artifacts: "SCROLL TO PLAY THIS STEP", "Serious Eats / <photographer>" credit lines
  - section headers and manual bullets inside ingredients
  - PhotoSwipe gallery JSON as a source of extra recipe images

Incremental: an HTML file is skipped if a sibling .md already exists, so
hand-edited Markdown is preserved and existing recipe files are never
overwritten. index.md is the sole exception -- it is always regenerated so
newly added recipes appear in the listing.
"""
import argparse
import glob
import json
import os
import re
import sys

from bs4 import BeautifulSoup, NavigableString, Tag, Comment

ROOT = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------- helpers

ZW_CHARS = "﻿⠀​ "          # BOM, braille blank, zero-width space, nbsp


def clean(s: str) -> str:
    for ch in ZW_CHARS:
        s = s.replace(ch, " ")
    return s


def collapse(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def normalize(s: str) -> str:
    return collapse(clean(s))


def frag_to_lines(node) -> list:
    """Convert an element's inline HTML to markdown lines, splitting on <br>."""
    lines = [""]

    def emit(s):
        lines[-1] += s

    def walk(n):
        if isinstance(n, Comment):
            return
        elif isinstance(n, NavigableString):
            emit(str(n))
        elif n.name == "br":
            lines.append("")
        elif n.name in ("strong", "b"):
            emit("**")
            for c in n.children:
                walk(c)
            emit("**")
        elif n.name in ("em", "i"):
            emit("*")
            for c in n.children:
                walk(c)
            emit("*")
        elif n.name == "a":
            text = n.get_text()
            href = n.get("href", "")
            emit(f"[{text}]({href})" if href else text)
        else:
            for c in n.children:
                walk(c)

    walk(node)
    return [clean(x).strip() for x in lines]


# ---------------------------------------------------------------- artifacts / rules

ARTIFACT_RE = re.compile(r"^(SCROLL\s+TO\s+PLAY\s+THIS\s+STEP|Serious\s+Eats\b.*)$", re.I)
ORPHAN_MARKER_RE = re.compile(r"^\d+[\.\)]$")
MANUAL_NUM_RE = re.compile(r"^(\d+)([\.\)]?)\s+(.*)$", re.S)
BULLET_CHARS = "•◦▪·-–—~\"'‘’“”("
LOWER_START = re.compile(r"^[a-z]")
CONT_END_RE = re.compile(r"[,;:—–,]$")
NO_TERMINAL_RE = re.compile(r"[.!?]\s*$")


def is_artifact(line: str) -> bool:
    return bool(ARTIFACT_RE.match(line.strip()))


def is_manual_step(line: str, expected: int):
    """Return remainder if line is a manually numbered step matching `expected`."""
    m = MANUAL_NUM_RE.match(line)
    if not m:
        return None
    num, sep, rest = int(m.group(1)), m.group(2), m.group(3)
    if num != expected:
        return None
    if sep or (rest and rest[0].isupper()):
        return rest.strip()
    return None


def strip_emphasis(s: str) -> str:
    return s.strip().strip("*_").strip()


def is_bold_subhead(line: str) -> bool:
    s = strip_emphasis(line)
    if not (2 <= len(s) <= 45):
        return False
    if NO_TERMINAL_RE.search(s):
        return False
    core = s.rstrip(":").strip()
    letters = [c for c in core if c.isalpha()]
    if len(letters) < 2:
        return False
    if s.endswith(":"):
        return True
    if core == core.upper():
        return True
    if len(s) <= 20:
        return True
    return False


def starts_like_continuation(line: str) -> bool:
    if not line:
        return False
    if LOWER_START.match(line):
        return True
    if line[0] in BULLET_CHARS:
        return True
    # non-ASCII symbol / emoji starts (bullets, check marks, etc.)
    if ord(line[0]) > 0x2000 and not line[0].isalpha():
        return True
    return False


# ---------------------------------------------------------------- section extraction

def get_sections(soup):
    """Return dict of the recipe's content sections (raw BeautifulSoup elements)."""
    recipe = soup.find("div", class_="recipe") or soup.body or soup
    return {
        "name": soup.find("h1", class_="name"),
        "categories": soup.find("p", class_="categories"),
        "metadata": soup.find("p", class_="metadata"),
        "photobox": soup.find("div", class_="photobox"),
        "ingredients": soup.find("div", class_="ingredients"),
        "description": soup.find("div", class_="description"),
        "directions": soup.find("div", class_="directions"),
        "notes": soup.find("div", class_="notes"),
        "nutrition": soup.find("div", class_="nutrition"),
    }


def md_inline(node) -> str:
    """Inline HTML -> markdown text (br -> space)."""
    return collapse(" ".join(frag_to_lines(node)))


def gallery_images(html_text: str):
    m = re.search(r"var items = (\[.*?\]);", html_text, re.S)
    if not m:
        return []
    try:
        items = json.loads(m.group(1))
    except json.JSONDecodeError:
        return []
    return [it.get("src") for it in items if it.get("src")]


def recipe_images(soup, html_text, recipe_dir):
    """Ordered, de-duplicated list of local image paths referenced by the recipe."""
    paths = []
    pb = soup.find("div", class_="photobox")
    if pb:
        img = pb.find("img")
        if img and img.get("src"):
            paths.append(img["src"])
    for src in gallery_images(html_text):
        if src not in paths:
            paths.append(src)
    # keep only local files that actually exist
    out = []
    for p in paths:
        if p.startswith("http") or p.startswith("data:"):
            continue
        if os.path.exists(os.path.join(recipe_dir, p)):
            if p not in out:
                out.append(p)
    return out


def photobox_link(soup):
    pb = soup.find("div", class_="photobox")
    if pb:
        a = pb.find("a")
        if a and (a.get("href") or "").startswith("http"):
            return a["href"]
    return None


def metadata_pairs(soup):
    """Extract [label, markdown-value] pairs from the metadata paragraph."""
    mp = soup.find("p", class_="metadata")
    if not mp:
        return []
    pairs = []
    label = None
    value_parts = []

    def flush():
        nonlocal label, value_parts
        if label:
            val = collapse("".join(value_parts))
            if val:
                pairs.append((label.rstrip(":").strip(), val))
        label, value_parts = None, []

    for child in mp.children:
        if isinstance(child, Comment):
            continue
        if isinstance(child, Tag):
            if child.name == "b":
                flush()
                label = child.get_text(strip=True)
            elif child.name == "a":
                href = child.get("href", "")
                txt = child.get_text(strip=True)
                value_parts.append(f"[{txt}]({href})" if href else txt)
            else:
                value_parts.append(md_inline(child))
        elif isinstance(child, NavigableString):
            value_parts.append(str(child))
    flush()
    return pairs


# ---------------------------------------------------------------- converters

def convert_ingredients(ing) -> list:
    out = []
    if not ing:
        return out
    for el in ing.find_all(["p", "li"], recursive=False):
        text = md_inline(el)
        if not text or is_artifact(text):
            continue
        # strip a manual bullet marker, possibly wrapped in bold markers
        plain = text.replace("**", "").replace("*", "").strip()
        if re.match(r"^[•◦▪·]\s*", plain):
            text = re.sub(r"^(\*\*)?\s*[•◦▪·]\s*", lambda m: m.group(1) or "", text, count=1)
            plain = re.sub(r"^[•◦▪·]\s*", "", plain)
        core = plain.strip()
        # section header?
        if (len(core) <= 40 and not NO_TERMINAL_RE.search(core)
                and (core.endswith(":")
                     or (core == core.upper() and len(re.sub(r"[^A-Za-z]", "", core)) >= 2))):
            out.append(f"- **{core}**")
            continue
        out.append(f"- {text}")
    return out


def convert_directions(d):
    """Rebuild the numbered step list, repairing exporter damage."""
    steps = []          # each: {"kind": "step", "num": n, "lines": [...]} or {"kind": "bold", "lines": [...]}
    emitted = set()     # normalized element texts already emitted (dedup)
    counter = 0
    prev_kind = None    # 'li' | 'p' | 'bold' | None
    prev_li_text = ""

    def last_line():
        if not steps:
            return ""
        return steps[-1]["lines"][-1] if steps[-1]["lines"] else ""

    def new_step(line):
        nonlocal counter
        counter += 1
        steps.append({"kind": "step", "num": counter, "lines": [line]})
        return steps[-1]

    def join(line):
        steps[-1]["lines"].append(line)

    def should_join_first_line(line, kind, current):
        if current is None:
            return False
        if starts_like_continuation(line):
            return True
        if kind == "li" and prev_li_text and len(prev_li_text) < 60 and not NO_TERMINAL_RE.search(prev_li_text):
            return True
        if CONT_END_RE.search(last_line()):
            return True
        return False

    for child in d.find_all(["ol", "p", "ul"], recursive=False):
        if child.name in ("ol", "ul"):
            for li in child.find_all("li", recursive=False):
                raw = normalize(li.get_text(" ", strip=True))
                if not raw or raw in emitted or is_artifact(raw):
                    continue
                emitted.add(raw)
                lines = [l for l in frag_to_lines(li) if l.strip()]
                if not lines:
                    continue
                new_step(lines[0])
                steps[-1]["lines"].extend(lines[1:])
                prev_kind = "li"
                prev_li_text = raw
        else:  # p
            raw = normalize(child.get_text(" ", strip=True))
            if not raw or raw in emitted or is_artifact(raw):
                continue
            emitted.add(raw)
            plines = [clean(l) for l in frag_to_lines(child)]
            first_content = True
            for line in plines:
                line = line.strip()
                if not line or is_artifact(line):
                    continue
                if ORPHAN_MARKER_RE.match(line):
                    continue
                if first_content:
                    first_content = False
                    rem = is_manual_step(line, counter + 1)
                    if rem:
                        new_step(rem)
                        prev_kind = "p"
                        continue
                    if should_join_first_line(line, prev_kind, steps[-1] if steps else None):
                        join(line)
                        prev_kind = "p"
                        continue
                    if is_bold_subhead(line):
                        steps.append({"kind": "bold", "lines": [strip_emphasis(line)]})
                        prev_kind = "bold"
                        continue
                    new_step(line)
                    prev_kind = "p"
                else:
                    # continuation line inside the same paragraph
                    rem = is_manual_step(line, counter + 1)
                    if rem:
                        new_step(rem)
                        prev_kind = "p"
                    elif steps:
                        join(line)
                    else:
                        new_step(line)
                        prev_kind = "p"
    return steps


def convert_simple_list(container) -> list:
    """Notes: bullets from <p> children and <ol>/<ul><li> children."""
    out = []
    if not container:
        return out
    for el in container.find_all(["p", "ol", "ul"], recursive=False):
        items = el.find_all("li", recursive=False) if el.name in ("ol", "ul") else [el]
        for item in items:
            text = md_inline(item)
            if not text or is_artifact(text):
                continue
            text = re.sub(r"^Notes?:\s*", "", text)
            out.append(f"- {text}")
    return out


def convert_nutrition(container) -> list:
    """Nutrition: one bullet per line (label lines are <br> separated)."""
    out = []
    if not container:
        return out
    for el in container.find_all(["p", "ol", "ul"], recursive=False):
        items = el.find_all("li", recursive=False) if el.name in ("ol", "ul") else [el]
        for item in items:
            for line in frag_to_lines(item):
                line = line.strip()
                if not line or is_artifact(line):
                    continue
                out.append(f"- {line}")
    return out


def convert_description(container) -> list:
    paras = []
    if not container:
        return paras
    for p in container.find_all("p", recursive=False):
        text = md_inline(p)
        if text and not is_artifact(text):
            paras.append(text)
    return paras


def render_directions(steps) -> str:
    md = []
    for blk in steps:
        indent_base = ""
        if blk["kind"] == "step":
            prefix = f"{blk['num']}. "
            indent_base = " " * len(prefix)
            lines = blk["lines"]
            md.append(prefix + lines[0])
            for extra in lines[1:]:
                md.append(indent_base + extra)
        else:  # bold subheading, optionally with attached detail lines
            lines = blk["lines"]
            md.append(f"**{lines[0]}**")
            for extra in lines[1:]:
                md.append("  " + extra)
    return "\n".join(md)


def convert_recipe(html_path) -> str:
    with open(html_path, encoding="utf-8-sig", errors="replace") as fh:
        html_text = fh.read()
    soup = BeautifulSoup(html_text, "html.parser")
    sec = get_sections(soup)
    recipe_dir = os.path.dirname(html_path)

    name = sec["name"].get_text(strip=True) if sec["name"] else os.path.splitext(os.path.basename(html_path))[0]

    md = [f"# {name}", ""]

    # images
    img_paths = recipe_images(soup, html_text, recipe_dir)
    if img_paths:
        link = photobox_link(soup)
        first = img_paths[0]
        if link:
            md.append(f"[![{name}]({first})]({link})")
        else:
            md.append(f"![{name}]({first})")
        for extra in img_paths[1:]:
            md.append(f"![{name}]({extra})")
        md.append("")

    # metadata
    meta_lines = []
    for label, value in metadata_pairs(soup):
        meta_lines.append(f"**{label}:** {value}")
    cat = sec["categories"]
    if cat and cat.get_text(strip=True):
        meta_lines.append(f"**Categories:** {cat.get_text(strip=True)}")
    if meta_lines:
        md.extend(meta_lines)
        md.append("")

    # ingredients
    ing = convert_ingredients(sec["ingredients"])
    if ing:
        md.append("## Ingredients")
        md.append("")
        md.extend(ing)
        md.append("")

    # description
    desc = convert_description(sec["description"])
    if desc:
        md.append("## Description")
        md.append("")
        md.extend(desc)
        md.append("")

    # directions
    if sec["directions"]:
        steps = convert_directions(sec["directions"])
        rendered = render_directions(steps)
        if rendered.strip():
            md.append("## Directions")
            md.append("")
            md.append(rendered)
            md.append("")

    # notes
    notes = convert_simple_list(sec["notes"])
    if notes:
        md.append("## Notes")
        md.append("")
        md.extend(notes)
        md.append("")

    # nutrition
    nutr = convert_nutrition(sec["nutrition"])
    if nutr:
        md.append("## Nutrition")
        md.append("")
        md.extend(nutr)
        md.append("")

    return "\n".join(md).rstrip() + "\n"


def recipe_name(html_path: str) -> str:
    """Best-effort recipe title from a recipe HTML file."""
    with open(html_path, encoding="utf-8-sig", errors="replace") as fh:
        soup = BeautifulSoup(fh.read(), "html.parser")
    h1 = soup.find("h1", class_="name")
    if h1 and h1.get_text(strip=True):
        return h1.get_text(strip=True)
    return os.path.splitext(os.path.basename(html_path))[0]


def convert_index(html_path) -> str:
    with open(html_path, encoding="utf-8-sig", errors="replace") as fh:
        html_text = fh.read()
    soup = BeautifulSoup(html_text, "html.parser")
    h1 = soup.find("h1")
    title = h1.get_text(strip=True) if h1 else "Recipes"
    md = [f"# {title}", ""]
    listed = set()
    for a in soup.find_all("a", href=True):
        href = a["href"]
        text = a.get_text(strip=True)
        if href.lower().endswith(".html"):
            href = href[:-len(".html")] + ".md"
            listed.add(href.replace(os.sep, "/"))
        md.append(f"- [{text}](<{href}>)")
    # recipes added to Recipes/ after the original export: append them so the
    # table of contents stays complete without hand-editing index.html
    extras = []
    for recipe in sorted(glob.glob(os.path.join(ROOT, "Recipes", "*.html"))):
        rel = os.path.relpath(recipe, ROOT).replace(os.sep, "/")
        md_rel = rel[:-len(".html")] + ".md"
        if md_rel not in listed:
            extras.append(f"- [{recipe_name(recipe)}](<{md_rel}>)")
    if extras:
        md.append("")
        md.append("<!-- Recipes added after the original export: -->")
        md.extend(extras)
    return "\n".join(md).rstrip() + "\n"


# ---------------------------------------------------------------- main

def main():
    parser = argparse.ArgumentParser(
        description="Convert recipe HTML exports to Markdown. "
                    "Skips any HTML file whose sibling .md already exists; "
                    "index.md is the only output that may be overwritten.")
    args = parser.parse_args()

    converted, skipped = [], []

    # index.md is always regenerated: it is the table of contents and must list
    # recipes added since the last run.
    index_path = os.path.join(ROOT, "index.html")
    if os.path.exists(index_path):
        out = os.path.join(ROOT, "index.md")
        with open(out, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(convert_index(index_path))
        converted.append(out)
        print(f"converted: {os.path.relpath(out, ROOT)}")

    recipe_files = sorted(glob.glob(os.path.join(ROOT, "Recipes", "*.html")))
    for html_path in recipe_files:
        md_path = html_path[:-len(".html")] + ".md"
        # An existing .md always blocks reconversion unless it is index.md --
        # the only file that may be overwritten with a new version.
        if os.path.exists(md_path) and os.path.basename(md_path) != "index.md":
            skipped.append(html_path)
            continue
        try:
            content = convert_recipe(html_path)
        except Exception as e:
            print(f"ERROR {html_path}: {e}", file=sys.stderr)
            raise
        with open(md_path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
        converted.append(md_path)
        print(f"converted: {os.path.relpath(md_path, ROOT)}")

    print(f"\nConverted {len(converted)} file(s); skipped {len(skipped)} HTML file(s) "
          f"that already have a .md (only index.md is overwritten)")


if __name__ == "__main__":
    main()
