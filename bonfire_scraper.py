"""
bonfire_scraper.py
Scrapes open opportunities from:
  https://cayman.bonfirehub.com/portal/?tab=openOpportunities

Requirements:
  pip install pydoll-python

Also needs Google Chrome installed:
  https://www.google.com/chrome/

Usage:
  python bonfire_scraper.py

Output:
  opportunities.json
"""

import asyncio
import json
import re
import sys
import logging
import traceback
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Optional

# ── pydoll imports (modern API: Chrome, ChromiumOptions, browser.start()) ──
try:
    from pydoll.browser.chromium import Chrome
    from pydoll.browser.options import ChromiumOptions
except Exception as _err:
    print("ERROR: Could not import pydoll.")
    print(f"  Reason: {_err}")
    print()
    traceback.print_exc()
    print()
    print(f"  Python executable : {sys.executable}")
    print(f"  Verify install    : {sys.executable} -c \"import pydoll; print(pydoll.__version__)\"")
    print(f"  Reinstall with    : {sys.executable} -m pip install --upgrade pydoll-python")
    sys.exit(1)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)

BASE_URL = "https://cayman.bonfirehub.com/portal/?tab=openOpportunities"
OUTPUT_FILE = "opportunities.json"


# ─────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────

def clean(text: str) -> str:
    """Strip excess whitespace from scraped text."""
    return re.sub(r"\s+", " ", (text or "").strip())


async def js(tab, script: str, default=None):
    """Run JS on the tab, return result or default on error."""
    try:
        raw = await tab.execute_script(script)

        # pydoll returns a DevTools protocol envelope; unwrap primitives.
        if isinstance(raw, dict):
            outer = raw.get("result", {})
            if isinstance(outer, dict) and outer.get("exceptionDetails"):
                return default

            inner = outer.get("result", {})
            if isinstance(inner, dict):
                if "value" in inner:
                    return inner["value"]
                if inner.get("type") == "undefined":
                    return default

        return raw if raw is not None else default
    except Exception as e:
        log.debug(f"JS error: {e}")
        return default


async def wait_for_any(tab, selectors: List[str], timeout: int = 10) -> bool:
    """Try each CSS selector in turn; return True when one is found."""
    for selector in selectors:
        try:
            await tab.find(selector, timeout=timeout)
            log.info(f"Page ready (matched: {selector})")
            return True
        except Exception:
            continue
    return False


async def wait_for_content(tab, min_text_len: int = 200, timeout: int = 15) -> bool:
    """
    Wait until page body has meaningful text.
    This avoids scraping too early while anti-bot/interstitial content is still resolving.
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout

    while loop.time() < deadline:
        title = await js(tab, "document.title || ''", default="")
        text_len = await js(
            tab,
            "document.body && document.body.innerText ? document.body.innerText.length : 0",
            default=0,
        )

        if isinstance(text_len, (int, float)) and text_len >= min_text_len:
            return True

        if isinstance(title, str) and "just a moment" in title.lower():
            log.info("Waiting for anti-bot/interstitial page to clear...")

        await asyncio.sleep(1)

    return False


# ─────────────────────────────────────────────
# Extract opportunity cards from the listing page
# ─────────────────────────────────────────────

async def get_opportunity_cards(tab) -> List[Dict]:
    log.info("Extracting opportunity cards from listing page...")

    found = await wait_for_any(tab, [
        "[class*='opportunity-item']",
        "[class*='opportunit']",
        "table tbody tr",
        ".portal-opportunity",
        "[data-opportunity]",
        "li[class*='item']",
        "a[href*='opportunities']",
    ], timeout=12)

    if not found:
        log.warning("Could not detect opportunity cards — waiting extra 5s...")
        await asyncio.sleep(5)

    cards_js = """
    (() => {
        const results = [];
        const seen = new Set();

        // Strategy 1: any <a> whose href contains 'opportunities'
        const links = Array.from(document.querySelectorAll('a[href*="opportunities"]'));
        links.forEach((link) => {
            const href = link.getAttribute('href') || '';
            if (!href || seen.has(href)) return;
            seen.add(href);

            // Walk up to find a meaningful container
            let container = link;
            for (let i = 0; i < 6; i++) {
                if (!container.parentElement) break;
                container = container.parentElement;
                if (container.innerText && container.innerText.trim().length > 20) break;
            }

            const lines = (container.innerText || '')
                .split('\\n')
                .map((s) => s.trim())
                .filter((s) => s.length > 0);

            results.push({
                url: href.startsWith('http') ? href : 'https://cayman.bonfirehub.com' + href,
                raw_text: lines,
                link_text: (link.innerText || '').trim()
            });
        });

        // Strategy 2: table rows (fallback)
        if (results.length === 0) {
            const rows = Array.from(document.querySelectorAll('tbody tr'));
            rows.forEach((row) => {
                const cells = Array.from(row.querySelectorAll('td'));
                const rowLink = row.querySelector('a');
                const href = rowLink ? (rowLink.getAttribute('href') || '') : '';
                if (!href || seen.has(href)) return;
                seen.add(href);
                results.push({
                    url: href.startsWith('http') ? href : 'https://cayman.bonfirehub.com' + href,
                    raw_text: cells.map((c) => c.innerText.trim()).filter(Boolean),
                    link_text: rowLink ? rowLink.innerText.trim() : ''
                });
            });
        }

        return JSON.stringify(results);
    })()
    """

    raw = await js(tab, cards_js, default="[]")
    try:
        parsed = json.loads(raw) if isinstance(raw, str) else raw
    except json.JSONDecodeError:
        parsed = []

    if not isinstance(parsed, list):
        parsed = []

    normalized = []
    for item in parsed:
        if isinstance(item, dict):
            raw_text = item.get("raw_text", [])
            if not isinstance(raw_text, list):
                raw_text = []

            normalized.append({
                "url": item.get("url", ""),
                "raw_text": raw_text,
                "link_text": item.get("link_text", ""),
            })
        elif isinstance(item, str) and item:
            normalized.append({
                "url": item,
                "raw_text": [],
                "link_text": "",
            })

    log.info(f"Found {len(normalized)} opportunity link(s)")
    return normalized


# ─────────────────────────────────────────────
# Scrape a single opportunity detail page
# ─────────────────────────────────────────────

async def scrape_opportunity_detail(tab, url: str) -> Dict:
    log.info(f"  -> {url}")
    await tab.go_to(url)
    await asyncio.sleep(1.5)

    await wait_for_any(tab, [
        "[class*='opportunity']", "h1", "main", ".content", "[class*='detail']"
    ], timeout=10)
    await wait_for_content(tab, min_text_len=200, timeout=20)

    detail_js = """
    (() => {
        const d = {};

        // Title
        const titleEl = document.querySelector('h1') ||
                        document.querySelector('h2') ||
                        document.querySelector('[class*="title"]');
        d.title = titleEl ? titleEl.innerText.trim() : '';

        // Key/value fields
        d.fields = {};

        // dt/dd pairs
        Array.from(document.querySelectorAll('dt')).forEach((dt) => {
            const dd = dt.nextElementSibling;
            if (dd && dd.tagName === 'DD') {
                d.fields[dt.innerText.trim()] = dd.innerText.trim();
            }
        });

        // label-like elements
        Array.from(document.querySelectorAll('[class*="label"],[class*="field-name"],strong')).forEach((lbl) => {
            const key = lbl.innerText.trim().replace(/:$/, '');
            if (!key || key.length > 80) return;
            let sib = lbl.nextElementSibling;
            if (!sib) sib = lbl.parentElement && lbl.parentElement.nextElementSibling;
            if (sib) {
                const val = sib.innerText.trim();
                if (val && val !== key) d.fields[key] = val;
            }
        });

        // 2-column table rows
        Array.from(document.querySelectorAll('tr')).forEach((tr) => {
            const cells = Array.from(tr.querySelectorAll('th,td'));
            if (cells.length === 2) {
                const key = cells[0].innerText.trim().replace(/:$/, '');
                const val = cells[1].innerText.trim();
                if (key && val && key.length < 80) d.fields[key] = val;
            }
        });

        // Description
        const descEl = document.querySelector('[class*="description"]') ||
                       document.querySelector('[class*="scope"]') ||
                       document.querySelector('[class*="detail"] p') ||
                       document.querySelector('main p');
        d.description = descEl ? descEl.innerText.trim() : '';

        // Attachments
        d.attachments = Array.from(document.querySelectorAll(
            'a[href*=".pdf"],a[href*="download"],a[href*="document"],[class*="attachment"] a,[class*="document"] a'
        )).map((a) => {
            return { name: (a.innerText.trim() || a.getAttribute('title') || ''), url: a.href || '' };
        }).filter((a) => a.url);

        // Dates found anywhere on page
        const datePattern = /\\b(\\w+ \\d{1,2},?\\s*\\d{4}|\\d{1,2}\\/\\d{1,2}\\/\\d{4}|\\d{4}-\\d{2}-\\d{2})\\b/g;
        const pageText = document.body && document.body.innerText ? document.body.innerText : '';
        const matches = pageText.match(datePattern) || [];
        d.dates_found = Array.from(new Set(matches));

        // Status badge
        const statusEl = document.querySelector('[class*="status"],[class*="badge"],[class*="type"]');
        d.status = statusEl ? statusEl.innerText.trim() : '';

        // Current URL
        d.url = window.location.href;

        // Full page text (first 3000 chars as fallback)
        const mainEl = document.querySelector('main') ||
                       document.querySelector('[class*="content"]') ||
                       document.body;
        d.full_text = mainEl ? mainEl.innerText.trim().substring(0, 3000) : '';

        return JSON.stringify(d);
    })()
    """

    detail_raw = await js(tab, detail_js, default="{}")
    try:
        detail = json.loads(detail_raw) if isinstance(detail_raw, str) else detail_raw
    except json.JSONDecodeError:
        detail = {}

    if not isinstance(detail, dict):
        detail = {}

    detail["scraped_at"] = datetime.utcnow().isoformat() + "Z"
    return detail


# ─────────────────────────────────────────────
# Main routine
# ─────────────────────────────────────────────

async def scrape_all():
    options = ChromiumOptions()
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument("--window-size=1400,900")
    # Uncomment to run headless (invisible):
    # options.add_argument("--headless=new")

    output = {
        "source": BASE_URL,
        "scraped_at": datetime.utcnow().isoformat() + "Z",
        "opportunities": [],
    }

    log.info("Launching Chrome...")
    async with Chrome(options=options) as browser:
        tab = await browser.start()   # new API (was get_tab())

        # Step 1: Load listing page
        log.info(f"Loading: {BASE_URL}")
        await tab.go_to(BASE_URL)
        await asyncio.sleep(3)

        # Dismiss cookie/consent banners if present
        for sel in ["[class*='accept']", "[class*='agree']", "[id*='accept']"]:
            try:
                el = await tab.find(sel, timeout=2)
                await el.click()
                await asyncio.sleep(0.5)
            except Exception:
                pass

        # Scroll to trigger lazy-loaded content
        await js(tab, "window.scrollTo(0, document.body.scrollHeight)")
        await asyncio.sleep(1.5)
        await js(tab, "window.scrollTo(0, 0)")
        await asyncio.sleep(0.5)

        # Step 2: Collect opportunity links
        cards = await get_opportunity_cards(tab)

        if not cards:
            html = await js(tab, "return document.documentElement.outerHTML", default="")
            Path("debug_page.html").write_text(html, encoding="utf-8")
            log.error("No opportunities found. Raw HTML saved to debug_page.html for inspection.")
            return output

        # Deduplicate by URL
        seen = set()
        unique_cards = []
        for c in cards:
            if isinstance(c, dict):
                url = c.get("url", "")
                card_data = c
            elif isinstance(c, str):
                url = c
                card_data = {"url": c, "raw_text": [], "link_text": ""}
            else:
                continue

            if url and url not in seen:
                seen.add(url)
                unique_cards.append(card_data)

        log.info(f"Unique opportunities to scrape: {len(unique_cards)}")

        # Step 3: Scrape each detail page
        for i, card in enumerate(unique_cards, 1):
            url = card.get("url", "")
            if not url:
                continue

            log.info(f"[{i}/{len(unique_cards)}] Scraping...")
            detail = await scrape_opportunity_detail(tab, url)

            output["opportunities"].append({
                "index": i,
                "list_page": {
                    "url": url,
                    "preview_text": card.get("raw_text", []),
                    "link_text": card.get("link_text", ""),
                },
                "detail_page": detail,
            })

            await asyncio.sleep(1.5)

            if i % 5 == 0:
                _save(output)
                log.info(f"  Progress saved ({i} done)")

    output["total"] = len(output["opportunities"])
    _save(output)
    log.info(f"\nDone! {output['total']} opportunities saved to {OUTPUT_FILE}")
    return output


def _save(data: dict):
    Path(OUTPUT_FILE).write_text(
        json.dumps(data, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )


if __name__ == "__main__":
    print("=" * 60)
    print("  BonfireHub Opportunity Scraper")
    print(f"  Target : {BASE_URL}")
    print(f"  Output : {OUTPUT_FILE}")
    print("=" * 60)

    result = asyncio.run(scrape_all())
    if result and result.get("opportunities"):
        print("\nSample (first opportunity):")
        print(json.dumps(result["opportunities"][0], indent=2)[:1000])
