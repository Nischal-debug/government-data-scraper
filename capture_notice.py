"""Notice collector.

Stage 1, collect_notices(): listing pages only.
Stage 2, collect_notice_pages(): individual notice pages.
"""

import time

from requests.utils import requote_uri

from adapters.kmc import crawl_kmc_listing, parse_municipality_notice
from config.sources import get_enabled_sources
from core.html_extractor import extract_text, find_content, find_content_files
from core.http_client import fetch_url

MAX_PAGES = 1  # MVP rule: only the first listing page
DELAY_SECONDS = 1  # pause before each notice request
METADATA_FIELDS = ("title", "published_date", "publisher", "author")


def collect_notices():
    """Return one result for every seed URL of every enabled source."""
    results = []

    for source in get_enabled_sources():
        seen_urls = set()  # notice URLs already kept for this source

        for seed_url in source["seed_urls"]:
            result = {
                "source_name": source["name"],
                "seed_url": seed_url,
                "listing_fetched": False,
                "notice_urls": [],
                "listing_attachments": {},  # {notice URL: [file URLs]}
                "errors": [],
            }
            results.append(result)

            try:
                listing = crawl_kmc_listing(
                    seed_url,
                    max_pages=MAX_PAGES,
                    settings=source.get("adapter"),
                )
            except Exception as error:  # one bad source must not stop the run
                result["errors"].append({"url": seed_url, "error": str(error)})
                continue

            result["listing_fetched"] = listing["pages_crawled"] > 0
            result["errors"] = listing["errors"]

            for notice_url in listing["notice_urls"]:
                if notice_url in seen_urls:
                    continue

                seen_urls.add(notice_url)
                result["notice_urls"].append(notice_url)
                files = listing["listing_attachments"].get(notice_url)

                if files:
                    result["listing_attachments"][notice_url] = files

    return results


def _unique_urls(urls):
    """Drop repeats, treating raw and percent-encoded Nepali URLs as equal."""
    unique = {}
    for url in urls:
        unique.setdefault(requote_uri(url), url)
    return list(unique.values())


def _process_notice(page, settings, listing_files):
    """Fetch one notice and fill in its page dictionary."""
    response = fetch_url(page["notice_url"])

    if not response["success"]:
        page["error"] = response["error"]
        return

    page["final_url"] = response["final_url"]
    page["content_type"] = response["content_type"]
    content_type = (response["content_type"] or "").lower()
    looks_like_html = (response["text"] or "").lstrip().startswith("<")

    if not ("html" in content_type or (not content_type and looks_like_html)):
        page["status"] = "non_html"
        if "pdf" in content_type or content_type.startswith("image/"):
            page["attachment_urls"] = _unique_urls(
                [response["final_url"]] + listing_files
            )
        return

    page["status"] = "html"
    html = response["text"]
    parsed = parse_municipality_notice(
        html, response["final_url"], settings, listing_files
    )
    for field in METADATA_FIELDS:
        page[field] = parsed.get(field) or None

    page["attachment_urls"] = _unique_urls(parsed["attachment_urls"])

    selector = settings.get("content_selector")
    if not selector:
        page["error"] = "content_selector is not set for this source"
        return

    content = find_content(html, selector)
    page["text"] = extract_text(content) or None
    page["attachment_urls"] = _unique_urls(
        page["attachment_urls"]
        + find_content_files(content, response["final_url"])
    )

    if page["text"] is None:
        page["error"] = "Content element has no text (possibly image or PDF only)"


def collect_notice_pages(listing_results):
    """Take the results of collect_notices() and return one dict per notice."""
    settings_by_name = {
        source["name"]: source.get("adapter") or {}
        for source in get_enabled_sources()
    }
    pages = []

    for result in listing_results:
        for notice_url in result["notice_urls"]:
            listing_files = result["listing_attachments"].get(notice_url, [])
            page = {
                "source_name": result["source_name"],
                "notice_url": notice_url,
                **dict.fromkeys(METADATA_FIELDS),  # None until parsed
                "final_url": None,
                "content_type": None,
                "status": "failed",  # "failed", "html" or "non_html"
                "text": None,
                "attachment_urls": list(listing_files),
                "error": None,
            }
            pages.append(page)
            time.sleep(DELAY_SECONDS)

            try:
                _process_notice(page, settings_by_name[result["source_name"]],
                                listing_files)
            except Exception as error:  # one bad notice must not stop the run
                page["error"] = str(error)

    return pages
