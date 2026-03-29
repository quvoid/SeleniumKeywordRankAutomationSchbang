"""
Dual SERP Rank Scraper — Parallel + Capped at 100
==================================================
Changes:
  - Parallel Chrome instances (WORKER_COUNT) via ThreadPoolExecutor
  - WebDriverWait replaces bare time.sleep for page load
  - SEO rank capped at 100 → writes ">100" and stops paginating
  - Batch sheet writes (one update per keyword, same as before but with cap logic)
  - Per-worker driver lifecycle (create once, reuse across keywords)
"""

import os
import tempfile
import time
import random
import logging
import threading
from datetime import datetime, timezone
from urllib.parse import urlparse
from concurrent.futures import ThreadPoolExecutor, as_completed

import gspread
from google.oauth2 import service_account

import undetected_chromedriver as uc
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

# ── CONFIG ──────────────────────────────────────────────────────────────────
SHEETS_ID          = "17PWs8pVJu01_ksNmnTAhjBrOCQbPZznqCBHaxNrsIEg"
SERVICE_ACCOUNT_FILE = "service_account.json"
TARGET_DOMAIN      = "5paisa.com"
SHEET_TAB          = "Sheet3"
WORKER_COUNT       = 3        # parallel Chrome windows — keep ≤ 5 to avoid blocks
SEO_RANK_CAP       = 100      # stop searching once SEO rank exceeds this

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.readonly",
]

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(threadName)s] %(message)s")
log = logging.getLogger(__name__)

# ── SHEET HELPERS ────────────────────────────────────────────────────────────
_sheet_lock  = threading.Lock()   # gspread is not thread-safe
_driver_lock = threading.Lock()   # uc patches a shared .exe on Windows — serialize creation

def get_sheet():
    creds = service_account.Credentials.from_service_account_file(
        SERVICE_ACCOUNT_FILE, scopes=SCOPES
    )
    gc = gspread.authorize(creds)
    return gc.open_by_key(SHEETS_ID)

def read_keywords(sheet):
    ws = sheet.worksheet(SHEET_TAB)
    col = ws.col_values(1)
    return [(i + 1, v.strip()) for i, v in enumerate(col) if i != 0 and v.strip()]

def write_result(sheet, row, ui_rank, seo_rank, page, url):
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    with _sheet_lock:
        ws = sheet.worksheet(SHEET_TAB)
        ws.update(
            values=[[ui_rank, seo_rank, page, url, now]],
            range_name=f"B{row}:F{row}",
        )

# ── DRIVER ────────────────────────────────────────────────────────────────────
def create_driver():
    options = uc.ChromeOptions()
    options.headless = False
    options.add_argument("--start-maximized")
    # Each worker gets its own temp profile so instances don't clash
    profile_dir = os.path.join(tempfile.gettempdir(), f"chrome-profile-{threading.get_ident()}")
    options.add_argument(f"--user-data-dir={profile_dir}")

    # On Windows, uc patches a single shared chromedriver.exe.
    # Serialise creation so threads don't fight over the file.
    with _driver_lock:
        driver = uc.Chrome(options=options)
        time.sleep(2)   # let the first patch fully finish before next thread enters
    return driver

# ── SCRAPER ───────────────────────────────────────────────────────────────────
def scrape_serp(driver, keyword):
    try:
        url = f"https://www.google.com/search?q={keyword}&hl=en&gl=in&pws=0"
        driver.get(url)

        # Wait until the search result container is present (faster than bare sleep)
        WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.ID, "search"))
        )

        ui_rank  = 0
        seo_rank = 0
        page     = 1

        while True:
            # ── Early-exit if already past cap ──────────────────────────────
            if seo_rank >= SEO_RANK_CAP:
                return ">100", ">100", page, "—"

            blocks = driver.find_elements(
                By.XPATH, "//div[@id='search']/div/div/div"
            )
            seen_urls = set()

            for block in blocks:
                # ── Top Stories carousel ─────────────────────────────────────
                try:
                    stories = block.find_elements(By.XPATH, ".//a[h3]")
                    if len(stories) > 3:
                        for s in stories:
                            href = s.get_attribute("href")
                            if href and href not in seen_urls:
                                seen_urls.add(href)
                                ui_rank += 1
                        continue
                except Exception:
                    pass

                # ── Normal organic result ────────────────────────────────────
                try:
                    link = block.find_element(By.XPATH, ".//a[h3]")
                    href = link.get_attribute("href")
                except Exception:
                    continue

                if not href or "google.com" in href or href in seen_urls:
                    continue

                seen_urls.add(href)
                ui_rank  += 1
                seo_rank += 1

                log.info(f"[Page {page}] UI {ui_rank} | SEO {seo_rank} → {href}")

                # ── Hit the cap? ─────────────────────────────────────────────
                if seo_rank >= SEO_RANK_CAP:
                    return ">100", ">100", page, "—"

                # ── Found target? ────────────────────────────────────────────
                if TARGET_DOMAIN in urlparse(href).netloc:
                    return ui_rank, seo_rank, page, href

            # ── Next page ────────────────────────────────────────────────────
            try:
                next_btn = driver.find_element(By.ID, "pnnext")
                driver.execute_script("arguments[0].click();", next_btn)
                page += 1

                # Wait for new results to load instead of fixed sleep
                WebDriverWait(driver, 10).until(
                    EC.staleness_of(blocks[0]) if blocks else EC.presence_of_element_located((By.ID, "search"))
                )
                time.sleep(random.uniform(1.5, 2.5))   # small polite delay
            except Exception:
                break

        return "Not found", "Not found", "-", "—"

    except Exception as e:
        log.warning(f"Error scraping '{keyword}': {e}")
        return "Error", "Error", "-", "—"

# ── WORKER ────────────────────────────────────────────────────────────────────
def worker(sheet, jobs):
    """One worker owns one Chrome instance and processes its list of jobs."""
    driver = create_driver()
    try:
        for row, keyword in jobs:
            log.info(f"Keyword: {keyword}")
            ui_rank, seo_rank, page, url = scrape_serp(driver, keyword)
            write_result(sheet, row, ui_rank, seo_rank, page, url)
            log.info(f"✓ {keyword} → UI: {ui_rank}, SEO: {seo_rank}, Page: {page}")
            time.sleep(random.uniform(4, 7))   # inter-keyword delay per worker
    finally:
        driver.quit()

# ── MAIN ──────────────────────────────────────────────────────────────────────
def run():
    sheet    = get_sheet()
    keywords = read_keywords(sheet)

    if not keywords:
        log.info("No keywords found.")
        return

    # Split keyword list into WORKER_COUNT roughly equal chunks
    chunks = [keywords[i::WORKER_COUNT] for i in range(WORKER_COUNT)]
    # Drop empty chunks if fewer keywords than workers
    chunks = [c for c in chunks if c]

    log.info(f"Starting {len(chunks)} workers for {len(keywords)} keywords")

    with ThreadPoolExecutor(max_workers=len(chunks), thread_name_prefix="Worker") as pool:
        futures = [pool.submit(worker, sheet, chunk) for chunk in chunks]
        for f in as_completed(futures):
            exc = f.exception()
            if exc:
                log.error(f"Worker error: {exc}")

    log.info("DONE — All keywords processed")

if __name__ == "__main__":
    run()