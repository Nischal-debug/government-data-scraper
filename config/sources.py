"""Source registry: the list of websites we collect information from."""

SOURCES = [
    {
        "name": "KMC",
        "organisation_type": "municipality",
        "country": "Nepal",
        "seed_urls": ["https://kathmandu.gov.np/en/notices"],
        "collection_mode": "listing",
        "enabled": True,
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