import time
import random
import logging
from datetime import datetime, timezone
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

import gspread
from google.oauth2 import service_account

import undetected_chromedriver as uc
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

# ─── CONFIG ─────────────────────────────────────────

SHEETS_ID = "17PWs8pVJu01_ksNmnTAhjBrOCQbPZznqCBHaxNrsIEg"
SERVICE_ACCOUNT_FILE = "service_account.json"
TARGET_DOMAIN = "5paisa.com"
SHEET_TAB = "Sheet2"

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.readonly",
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/122.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
}

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

# ─── GOOGLE SHEETS ─────────────────────────────────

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

def write_result(sheet, row, seo_rank, page, url):
    ws = sheet.worksheet(SHEET_TAB)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")

    ws.update(
        values=[[seo_rank, page, url, now]],
        range_name=f"B{row}:E{row}"
    )

# ─── FAST SCRAPER (REQUESTS) ───────────────────────

def scrape_fast(keyword, max_results=50):
    seo_rank = 0
    num_per_page = 10

    for start in range(0, max_results, num_per_page):

        url = f"https://www.google.com/search?q={keyword}&num={num_per_page}&start={start}&hl=en&gl=in&pws=0"

        try:
            resp = requests.get(url, headers=HEADERS, timeout=10)
        except:
            return "Error", "-", "—"

        if "unusual traffic" in resp.text.lower():
            return "Blocked", "-", "—"

        soup = BeautifulSoup(resp.text, "html.parser")
        results = soup.select("a h3")

        if not results:
            return "Blocked", "-", "—"

        for h3 in results:
            parent = h3.find_parent("a")
            if not parent:
                continue

            href = parent.get("href", "")
            if not href.startswith("http"):
                continue

            seo_rank += 1

            if TARGET_DOMAIN in urlparse(href).netloc:
                page = (seo_rank - 1) // 10 + 1
                return seo_rank, page, href

        time.sleep(random.uniform(1, 2))

    return "Not found", "-", "—"

# ─── SELENIUM SCRAPER (FIXED) ──────────────────────

def create_driver():
    options = uc.ChromeOptions()
    options.headless = False  # IMPORTANT: avoid Google blocking
    options.add_argument("--start-maximized")
    options.add_argument("--disable-blink-features=AutomationControlled")

    return uc.Chrome(options=options)

def scrape_selenium(driver, keyword):
    try:
        driver.get(f"https://www.google.com/search?q={keyword}&hl=en&gl=in&pws=0")

        # WAIT FOR RESULTS
        WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.XPATH, "//a[h3]"))
        )

        seo_rank = 0
        page = 1

        while True:

            results = driver.find_elements(By.XPATH, "//a[h3]")

            seen = set()

            for r in results:
                try:
                    href = r.get_attribute("href")
                except:
                    continue

                if not href or "google.com" in href:
                    continue

                if href in seen:
                    continue

                seen.add(href)

                seo_rank += 1

                print(f"[Page {page}] Rank {seo_rank}: {href}")

                if TARGET_DOMAIN in urlparse(href).netloc:
                    return seo_rank, page, href

            # NEXT PAGE
            try:
                next_btn = WebDriverWait(driver, 5).until(
                    EC.element_to_be_clickable((By.ID, "pnnext"))
                )
                driver.execute_script("arguments[0].click();", next_btn)

                page += 1

                WebDriverWait(driver, 10).until(
                    EC.presence_of_element_located((By.XPATH, "//a[h3]"))
                )

            except:
                break

        return "Not found", "-", "—"

    except Exception as e:
        log.warning(f"Selenium error: {e}")
        return "Error", "-", "—"

# ─── MAIN ──────────────────────────────────────────

def run():
    sheet = get_sheet()
    keywords = read_keywords(sheet)

    driver = create_driver()

    try:
        for i, (row, keyword) in enumerate(keywords, 1):
            print(f"\n[{i}/{len(keywords)}] {keyword}")

            # FAST TRY
            seo_rank, page, url = scrape_fast(keyword)

            if seo_rank in ["Blocked", "Error", "Not found"]:
                print("→ Switching to Selenium...")
                seo_rank, page, url = scrape_selenium(driver, keyword)

            write_result(sheet, row, seo_rank, page, url)

            print(f"SEO Rank: {seo_rank} | Page: {page}")

            time.sleep(random.uniform(1, 2))

    finally:
        driver.quit()

    print("\nDONE — Hybrid scraping complete")

if __name__ == "__main__":
    run()