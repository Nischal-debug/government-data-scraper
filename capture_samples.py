"""Temporary diagnostic: examine notice content containers in the two samples."""

import re
import unicodedata
from pathlib import Path

from bs4 import BeautifulSoup, NavigableString, Comment, Tag

ROOT = Path(__file__).parent
LMC_TITLE = "भूमि प्रशासन तथा नापी सेवा सञ्‍चालन सम्बन्धी सार्वजनिक सूचना।"
BLOCKS = {"h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "tr", "blockquote", "pre"}
CONTAINERS = {"div", "section", "article", "ul", "ol", "table", "tbody", "thead",
              "main", "aside", "nav", "header", "footer", "figure"}
lines = []


def out(text=""):
    lines.append(text)


def clean(text):
    # Collapses layout whitespace only. Nepali characters are not changed.
    return re.sub(r"[ \t\r\n]+", " ", text).strip()


def inline_text(tag):
    # No separator, so words split across <span> tags stay joined
    pieces = []
    for node in tag.descendants:
        if isinstance(node, Tag) and node.name == "br":
            pieces.append(" ")
        elif type(node) is NavigableString:
            pieces.append(str(node))
    return clean("".join(pieces))


def render(tag):
    """Print text with a label showing each paragraph, heading, list or row."""
    if tag.name in ("script", "style", "noscript", "svg"):
        return
    if tag.name == "tr":
        cells = [inline_text(c) for c in tag.find_all(["td", "th"], recursive=False)]
        out("  [table row] " + " | ".join(cells))
        return
    if tag.name in BLOCKS and not tag.find(list(BLOCKS | CONTAINERS)):
        if inline_text(tag):
            out(f"  [{tag.name}] {inline_text(tag)}")
        return
    if tag.name in ("ul", "ol", "table"):
        out(f"  <{tag.name} start>")
    loose = []

    def flush():
        if clean("".join(loose)):
            out(f"  [text in {tag.name}] {clean(''.join(loose))}")
        loose.clear()

    for child in tag.children:
        if isinstance(child, Comment):
            continue
        if isinstance(child, NavigableString):
            loose.append(str(child))
        elif child.name in BLOCKS | CONTAINERS or child.find(list(BLOCKS | CONTAINERS)):
            flush()
            render(child)
        elif child.name == "br":
            flush()
        elif child.name not in ("script", "style", "noscript", "svg"):
            loose.append(child.get_text())
    flush()
    if tag.name in ("ul", "ol", "table"):
        out(f"  <{tag.name} end>")


def label(tag):
    ident = f"#{tag['id']}" if tag.get("id") else ""
    classes = "".join("." + c for c in tag.get("class", [])[:4])
    return f"{tag.name}{ident}{classes} (text={len(inline_text(tag))})"


def outline(tag, depth=0, limit=3):
    out("  " * (depth + 1) + label(tag))
    if depth < limit:
        for child in tag.find_all(True, recursive=False):
            outline(child, depth + 1, limit)


def attachments(tag):
    out("Attachment links (contents not opened):")
    found = []
    for node in tag.select("a[href], img[src], iframe[src], embed[src]"):
        url = node.get("href") or node.get("src")
        out(f"  <{node.name}> {url}")
        found.append(url)
    if not found:
        out("  none in this element")


def load(filename):
    return BeautifulSoup((ROOT / filename).read_text(encoding="utf-8"), "html.parser")


def inspect_kmc():
    out("========== KMC: article .prose ==========")
    soup = load("sample_kmc_notice.html")
    matches = soup.select("article .prose")
    out(f"Matches: {len(matches)}")
    for element in matches:
        out("\nParent: " + label(element.parent))
        out("Parent's children:")
        for child in element.parent.find_all(True, recursive=False):
            out(("  -> " if child is element else "     ") + label(child))
        out("\nElement structure:")
        outline(element)
        out("\nVisible text:")
        render(element)
        inside = element.select("nav, header, footer, aside, form, button")
        out(f"\nPage-furniture tags inside: {[t.name for t in inside]}")
        attachments(element)
    for section in soup.select('[aria-label="Attachments"]'):
        out("\nSeparate Attachments section:")
        attachments(section)


def key(text):
    """For comparing only: ignore spaces and invisible joiners."""
    return re.sub(r"[\s\u200b-\u200d]", "", unicodedata.normalize("NFC", text))


def guess(element):
    names = " ".join([element.name, element.get("id", "")] + element.get("class", []))
    if element.name == "nav" or re.search(r"breadcrumb|navigation|pagination", names):
        return "navigation"
    if re.search(r"sidebar|related|share|comment|footer", names):
        return "unrelated"
    if element.name in ("h1", "h2") or key(inline_text(element)) == key(LMC_TITLE):
        return "repeated heading"
    return "possible content"


def inspect_lmc():
    out("\n\n========== LMC: .inside-content ==========")
    soup = load("sample_lmc_notice.html")
    containers = soup.select(".inside-content")
    out(f".inside-content matches: {len(containers)}")
    headings = [h for c in containers for h in c.find_all("h1")
                if key(inline_text(h)) == key(LMC_TITLE)]
    out(f"Matching H1 inside it: {len(headings)}")
    if not headings:
        out("All H1 on page: " + str([inline_text(h) for h in soup.find_all("h1")]))

    for heading in headings[:1]:
        for name, node in (("H1", heading), ("Parent", heading.parent),
                           ("Grandparent", heading.parent.parent)):
            out(f"\n{name}: {label(node)}")
            for side, siblings in (("before", node.find_previous_siblings(True, limit=3)),
                                   ("after", node.find_next_siblings(True, limit=5))):
                for sibling in siblings:
                    out(f"  sibling {side}: {label(sibling)}")

    for container in containers:
        out("\nStructure:")
        outline(container)
        out("\nEach direct child, with a guessed role:")
        content = container.select_one(".entry-content")
        parts = container.find_all(True, recursive=False)
        if content:
            parts = [p for p in parts if p is not content] + content.find_all(True, recursive=False)
        for part in parts:
            if inline_text(part) or part.select("a[href], img[src]"):
                out(f"\n--- {guess(part)}: {label(part)}")
                render(part)
                attachments(part)

    out("\nSelector comparison (matches, text length):")
    for selector in (".inside-content", ".inside-content .entry-content",
                     ".inside-content .entry-content > p",
                     ".inside-content .elementor-widget-theme-post-content",
                     ".inside-content .elementor-widget-text-editor"):
        found = soup.select(selector)
        out(f"  {selector}: {len(found)}, {sum(len(inline_text(t)) for t in found)}")


if __name__ == "__main__":
    for inspect in (inspect_kmc, inspect_lmc):
        try:
            inspect()
        except FileNotFoundError as error:
            out(f"File not found: {error.filename}")
    report = ROOT / "content_report.txt"
    report.write_text("\n".join(lines), encoding="utf-8")
    print("Wrote", report.name)
