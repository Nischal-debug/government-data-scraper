"""Entry point of the government data scraper."""

from config.sources import get_enabled_sources


def main():
    sources = get_enabled_sources()
    print(f"Enabled sources: {len(sources)}")

    for source in sources:
        print(f"\n{source['name']} ({source['organisation_type']}, {source['country']})")
        print(f"  Mode: {source['collection_mode']}")
        for url in source["seed_urls"]:
            print(f"  Seed URL: {url}")


if __name__ == "__main__":
    main()