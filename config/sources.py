"""Source registry: the list of websites we collect information from."""

SOURCES = [
    {
        "name": "KMC",
        "organisation_type": "municipality",
        "country": "Nepal",
        "seed_urls": ["https://kathmandu.gov.np/en/notices"],
        "collection_mode": "listing",
        "enabled": True,
        "adapter": {
            # CSS selector of the element holding the notice body text
            "content_selector": "div.prose.prose-sm.max-w-none",
        },
    },
    {
        "name": "LMC",
        "organisation_type": "municipality",
        "country": "Nepal",
        "seed_urls": ["https://lmc.gov.np/en/category/सूचना-तथा-समाचार/"],
        "collection_mode": "listing",
        "enabled": True,
        # Optional website settings. A source without them uses KMC behaviour.
        "adapter": {
            # Only the first N notice rows of the listing table are collected
            "max_notice_rows": 20,
            # Not confirmed yet. Set it after inspecting a real LMC notice page.
            "content_selector": None,
            "notice_link_selector": "a.ninja_table_permalink",
            "check_parent_path": False,
            "title_selectors": ['meta[property="og:title"]'],
            "title_suffix": "ललितपुर महानगरपालिका",
            "attachment_section_selector": ".lmc-attached-images",
            "listing_row_selector": "table tbody tr",
            "listing_attachment_selector": (
                'a[href*="/wp-content/uploads/"], '
                'img[src*="/wp-content/uploads/"]'
            ),
        },
    },
]


def get_enabled_sources():
    """Return only the sources that are switched on."""
    return [source for source in SOURCES if source["enabled"]]
