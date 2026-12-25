"""Entry point of the government data scraper."""

import json
from pathlib import Path

from capture_notice import collect_notice_pages, collect_notices
from core.extraction_engine import attach_documents

OUTPUT_FILE = Path("notices.json")
NOTICE_KEYS = (
    "source_name", "title", "published_date", "publisher", "author",
    "notice_url", "final_url", "status", "text", "error",
)
PAGE_KEYS = (
    "page_number", "text", "requires_ocr", "ocr_reason", "readable_word_share",
    "ocr_text", "ocr_engine", "ocr_error",
)


def to_output(page):
    """Return the saved form of one notice. The input is not changed."""
    output = {key: page[key] for key in NOTICE_KEYS}
    output["attachments"] = [
        {
            "source_url": url,  # as listed for this notice
            "file_type": document["file_type"],
            "file_path": document["file_path"],
            "success": document["success"],
            "requires_ocr": document["requires_ocr"],
            "error": document["error"],
            "pages": [{key: p[key] for key in PAGE_KEYS} for p in document["pages"]],
        }
        # strict: fail loudly rather than silently drop an attachment
        for url, document in zip(
            page["attachment_urls"], page["documents"], strict=True
        )
    ]
    return output


def save_notices(pages):
    """Write all notices to OUTPUT_FILE as readable UTF-8 JSON."""
    notices = [to_output(page) for page in pages]
    OUTPUT_FILE.write_text(
        # default=str covers a date object returned by the parser
        json.dumps(notices, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )


def main():
    listing_results = collect_notices()

    for result in listing_results:
        for problem in result["errors"]:
            print(f"Listing error: {problem['url']}: {str(problem['error'])[:200]}")

    pages = collect_notice_pages(listing_results)
    pages = attach_documents(pages)
    save_notices(pages)  # before printing, so a console error cannot lose it
    attachments = {url for page in pages for url in page["attachment_urls"]}

    # Notices sharing a file share one result object, so count each only once
    results = list({id(d): d for page in pages for d in page["documents"]}.values())
    succeeded = [d for d in results if d["success"]]
    failed = [d for d in results if not d["success"]]
    unsaved_records = [d for d in results if d["record_error"]]

    print("\nCollection summary")
    print(f"  Notices discovered:           {len(pages)}")
    print(f"  Notice pages fetched (HTML):  {sum(p['status'] == 'html' for p in pages)}")
    print(f"  HTML pages with text:         {sum(p['text'] is not None for p in pages)}")
    print(f"  Non-HTML notice responses:    {sum(p['status'] == 'non_html' for p in pages)}")
    print(f"  Failed requests:              {sum(p['status'] == 'failed' for p in pages)}")
    print(f"  Attachment URLs discovered:   {len(attachments)}")
    print(f"  Attachment results:           {len(results)}")
    print(f"  Processed successfully:       {len(succeeded)}")
    print(f"  Requiring OCR:                {sum(d['requires_ocr'] for d in succeeded)}")
    print(f"  Failed download/extraction:   {len(failed)}")
    print(f"  Combined output:              {OUTPUT_FILE}")

    problems = [page for page in pages if page["error"]]
    if problems:
        print(f"\nProblems ({len(problems)}):")
        for page in problems:
            print(f"  [{page['source_name']}] {page['notice_url']}")
            print(f"    {str(page['error'])[:200]}")

    if failed:
        print(f"\nAttachment failures ({len(failed)}):")
        for document in failed:
            print(f"  {document['source_url']}")
            print(f"    {str(document['error'])[:200]}")

    if unsaved_records:
        print(f"\nJSON records not saved ({len(unsaved_records)}):")
        for document in unsaved_records:
            print(f"  {document['record_error'][:200]}")


if __name__ == "__main__":
    main()
