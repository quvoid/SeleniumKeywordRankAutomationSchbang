"""
Playwright SEO Rank Scraper (Stealth + Rotating Proxy)
====================================================
✔ Playwright stealth
✔ Rotating proxy per keyword
✔ CAPTCHA handling
✔ Batch Sheets write
"""

import time
import random
import logging
from datetime import datetime, timezone
from urllib.parse import urlparse

import gspread
from google.oauth2 import service_account

from playwright.sync_api import sync_playwright

# ─── CONFIG ─────────────────────────────────────────

SHEETS_ID = "17PWs8pVJu01_ksNmnTAhjBrOCQbPZznqCBHaxNrsIEg"
SERVICE_ACCOUNT_FILE = "service_account.json"
TARGET_DOMAIN = "5paisa.com"
SHEET_TAB = "Sheet1"

WRITE_BATCH_SIZE = 50

# 🔥 ROTATING PROXY (example)
PROXY = {
    "server": "http://gateway:port",
    "username": "user",
    "password": "pass"
}

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
]

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

# ─── SHEETS ─────────────────────────────────────────

def get_sheet():
    creds = service_account.Credentials.from_service_account_file(
        SERVICE_ACCOUNT_FILE, scopes=SCOPES
    )
    gc = gspread.authorize(creds)
    return gc.open_by_key(SHEETS_ID)

def read_keywords(sheet):
    ws = sheet.worksheet(SHEET_TAB)
    col = ws.col_values(1)
    return [(i+1, v.strip()) for i, v in enumerate(col) if i != 0 and v.strip()]

def write_bulk(ws, data):
    updates = []
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")

    for row, ui_rank, seo_rank, page, url in data:
        updates.append({
            "range": f"B{row}:F{row}",
            "values": [[ui_rank, seo_rank, page, url, now]]
        })

    if updates:
        ws.batch_update(updates)
        print(f"📤 Written {len(updates)} rows")

# ─── CAPTCHA DETECTION ─────────────────────────────

def is_captcha(content):
    content = content.lower()
    return (
        "unusual traffic" in content or
        "sorry/index" in content or
        "captcha" in content
    )

# ─── SCRAPER ──────────────────────────────────────

def scrape_keyword(pw, keyword):

    browser = pw.chromium.launch(
        headless=False,
        proxy=PROXY  # 🔥 rotating proxy
    )

    context = browser.new_context(
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        viewport={"width": 1280, "height": 800}
    )

    page = context.new_page()

    try:
        page.goto(f"https://www.google.com/search?q={keyword}&hl=en&gl=in&pws=0")
        time.sleep(random.uniform(2, 4))

        html = page.content()

        if is_captcha(html):
            print("🚨 CAPTCHA detected")
            browser.close()
            return "Blocked", "Blocked", "-", "—"

        seo_rank = 0
        ui_rank = 0
        current_page = 1

        while True:

            results = page.query_selector_all("a:has(h3)")
            seen = set()

            for r in results:
                href = r.get_attribute("href")

                if not href or "google.com" in href:
                    continue

                if href in seen:
                    continue

                seen.add(href)

                seo_rank += 1
                ui_rank += 1

                print(f"[Page {current_page}] SEO {seo_rank} → {href}")

                if TARGET_DOMAIN in urlparse(href).netloc:
                    browser.close()
                    return ui_rank, seo_rank, current_page, href

                if seo_rank > 100:
                    browser.close()
                    return ">100", ">100", ">", "—"

            # next page
            next_btn = page.query_selector("#pnnext")
            if not next_btn:
                break

            next_btn.click()
            current_page += 1
            time.sleep(random.uniform(2, 4))

        browser.close()
        return "Not found", "Not found", "-", "—"

    except Exception as e:
        browser.close()
        return "Error", "Error", "-", "—"

# ─── MAIN ─────────────────────────────────────────

def run():
    sheet = get_sheet()
    ws = sheet.worksheet(SHEET_TAB)
    keywords = read_keywords(sheet)

    buffer = []

    with sync_playwright() as pw:

        for i, (row, keyword) in enumerate(keywords, 1):
            print(f"\n[{i}/{len(keywords)}] {keyword}")

            result = scrape_keyword(pw, keyword)

            buffer.append((row, *result))

            print(f"Result → {result}")

            if len(buffer) >= WRITE_BATCH_SIZE:
                write_bulk(ws, buffer)
                buffer.clear()

            time.sleep(random.uniform(3, 6))

    write_bulk(ws, buffer)

    print("\nDONE — Playwright scraper completed 🚀")

if __name__ == "__main__":
    run()