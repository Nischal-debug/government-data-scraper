"""One-off check of KMC notices whose page body has no text."""

import sys
from pathlib import Path

import core.extraction_engine as engine
# Change "capture_notice" if collect_notices() lives in another file
from capture_notice import collect_notice_pages, collect_notices

EMPTY = "Content element has no text"

sys.stdout.reconfigure(encoding="utf-8")
engine.DOWNLOAD_DIR = Path("downloads_diagnostic")  # leave downloads/ alone

listings = [r for r in collect_notices() if r["source_name"] == "KMC"]
for listing in listings:
    print("Listing fetched:", listing["listing_fetched"], "errors:", listing["errors"])

pages = collect_notice_pages(listings)
empty = [p for p in pages if (p["error"] or "").startswith(EMPTY)]
print(f"KMC notices: {len(pages)}, with empty body: {len(empty)}")
engine.attach_documents(empty)

for number, page in enumerate(empty, start=1):
    documents = page["documents"]
    pdf_pages = [p for d in documents for p in d["pages"]]
    good = sum(not p["requires_ocr"] for p in pdf_pages)

    if not documents:
        verdict = "NO ATTACHMENT FOUND: open the page and look"
    elif good:
        verdict = "TEXT IN ATTACHMENT"
    elif any(d["success"] for d in documents):
        verdict = "NEEDS OCR"
    else:
        verdict = "ATTACHMENTS FAILED"

    print(f"\n{number}. {page['notice_url']}\n   {verdict}")

    for d in documents:
        characters = sum(len("".join(p["text"].split())) for p in d["pages"])
        ocr = sum(p["requires_ocr"] for p in d["pages"])
        print(
            f"   - {d['source_url']}\n     ok={d['success']} type={d['file_type']} "
            f"pages={len(d['pages'])} needing_ocr={ocr} characters={characters} "
            f"error={d['error']}"
        )
