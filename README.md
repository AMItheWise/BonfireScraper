# BonfireScraper

A Python scraper that collects open procurement opportunities from BonfireHub and exports structured JSON for analysis, reporting, and portfolio demonstration.

Target portal:
- https://cayman.bonfirehub.com/portal/?tab=openOpportunities

## Why this project

This repository showcases practical web-scraping skills on a JavaScript-driven public procurement portal:
- Browser automation against dynamic content
- Resilient DOM extraction with fallback selectors
- Structured normalization into machine-friendly JSON
- Incremental save strategy for long runs
- Practical anti-fragility (waits, retries, content checks)

## Features

- Launches a real Chrome browser via `pydoll-python`
- Discovers opportunity links from listing pages using multiple strategies
- Opens each detail page and extracts:
  - title
  - key-value metadata fields
  - description text
  - attachments
  - dates found in page text
  - status
- Saves output to `opportunities.json`
- Writes partial progress every 5 records to reduce data loss risk
- Produces `debug_page.html` when listing extraction fails

## Tech stack

- Python 3.11+
- `pydoll-python`
- `asyncio`
- JSON output for downstream processing

## Project structure

```text
BonfireScraper/
  bonfire_scraper.py
  requirements.txt
  sample_data/
    opportunities.sample.json
  README.md
  LICENSE
  CONTRIBUTING.md
```

## Quick start

1. Clone the repository.
2. Create a virtual environment.
3. Install dependencies:

```bash
pip install -r requirements.txt
```

4. Run scraper:

```bash
python bonfire_scraper.py
```

## Output

Runtime output file:
- `opportunities.json` (ignored by git)

Repository sample file:
- `sample_data/opportunities.sample.json`

Top-level output shape:

```json
{
  "source": "https://cayman.bonfirehub.com/portal/?tab=openOpportunities",
  "scraped_at": "2026-04-05T00:00:00Z",
  "total": 0,
  "opportunities": []
}
```

Each opportunity contains:
- list-page preview data (`url`, `preview_text`, `link_text`)
- detail-page extraction (`title`, `fields`, `description`, `attachments`, `status`, `dates_found`, `url`, `scraped_at`)

## Ethical and legal notes

- Scrape responsibly and avoid aggressive request patterns.
- Respect platform terms of service and applicable local regulations.
- This project is intended for educational and portfolio use with publicly accessible data.

## Troubleshooting

If no opportunities are found:
- Check `debug_page.html` to inspect loaded HTML.
- Re-run with visible browser (default) to observe behavior.
- Confirm Chrome is properly installed.

If extraction is slow:
- The script intentionally waits between detail pages to reduce load.

## Roadmap

Potential improvements:
- CLI flags (`--headless`, `--output`, `--max-items`)
- retry/backoff policy for transient navigation failures
- optional CSV export
- test fixtures for parser logic

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE).
