"""Entry point of the government data scraper."""

from capture_notice import collect_notice_pages, collect_notices
from core.extraction_engine import attach_documents


def main():
    listing_results = collect_notices()

    for result in listing_results:
        for problem in result["errors"]:
            print(f"Listing error: {problem['url']}: {str(problem['error'])[:200]}")

    pages = collect_notice_pages(listing_results)
    pages = attach_documents(pages)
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