import time
import random
import logging
from datetime import datetime, timezone
from urllib.parse import urlparse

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
SHEET_TAB = "Sheet5"

WRITE_BATCH_SIZE = 50
RESTART_EVERY = 5

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

# ─── GOOGLE SHEETS ─────────────────────────────────

def get_sheet():
    creds = service_account.Credentials.from_service_account_file(
        SERVICE_ACCOUNT_FILE, scopes=SCOPES
    )
    return gspread.authorize(creds).open_by_key(SHEETS_ID)

def read_keywords(sheet):
    ws = sheet.worksheet(SHEET_TAB)
    col = ws.col_values(1)
    return [(i+1, v.strip()) for i, v in enumerate(col) if i != 0 and v.strip()]

def write_bulk(ws, data):
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    updates = []

    for row, seo, page, url in data:
        updates.append({
            "range": f"B{row}:E{row}",
            "values": [[seo, page, url, now]]
        })

    if updates:
        ws.batch_update(updates)
        print(f"📤 Written {len(updates)} rows")

# ─── DRIVER ───────────────────────────────────────

def create_driver():
    options = uc.ChromeOptions()
    options.add_argument("--start-maximized")
    options.add_argument("--disable-blink-features=AutomationControlled")

    # disable images (faster)
    prefs = {"profile.managed_default_content_settings.images": 2}
    options.add_experimental_option("prefs", prefs)

    return uc.Chrome(options=options)

# ─── CAPTCHA DETECTION ─────────────────────────────

def is_captcha(driver):
    try:
        page = driver.page_source.lower()
        return "unusual traffic" in page or "captcha" in page
    except:
        return False

# ─── SCRAPER ──────────────────────────────────────

def scrape_keyword(driver, keyword):

    try:
        print(f"\n🔍 {keyword}")

        driver.get(f"https://www.google.com/search?q={keyword}&hl=en&gl=in&pws=0")

        WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.XPATH, "//a[h3]"))
        )

        # CAPTCHA HANDLING
        if is_captcha(driver):
            print("🚨 CAPTCHA detected — solve manually")
            input("Press ENTER after solving...")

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

                print(f"[Page {page}] Rank {seo_rank}")

                if TARGET_DOMAIN in urlparse(href).netloc:
                    return seo_rank, page, href

                if seo_rank > 100:
                    return ">100", ">", "—"

            # next page
            try:
                next_btn = WebDriverWait(driver, 5).until(
                    EC.element_to_be_clickable((By.ID, "pnnext"))
                )
                next_btn.click()
                page += 1

                time.sleep(random.uniform(3, 6))

            except:
                break

        return "Not found", "-", "—"

    except Exception as e:
        print("❌ ERROR:", e)
        return "Error", "-", "—"

# ─── MAIN ─────────────────────────────────────────

def run():
    sheet = get_sheet()
    ws = sheet.worksheet(SHEET_TAB)
    keywords = read_keywords(sheet)

    driver = create_driver()
    buffer = []

    try:
        for i, (row, keyword) in enumerate(keywords, 1):

            # restart browser
            if i % RESTART_EVERY == 0:
                print("🔄 Restarting browser...")
                driver.quit()
                driver = create_driver()

            print(f"\n[{i}/{len(keywords)}]")

            result = scrape_keyword(driver, keyword)

            buffer.append((row, *result))

            print("Result →", result)

            # batch write
            if len(buffer) >= WRITE_BATCH_SIZE:
                write_bulk(ws, buffer)
                buffer.clear()

            time.sleep(random.uniform(4, 8))

    finally:
        driver.quit()

    write_bulk(ws, buffer)

    print("\n✅ DONE — Selenium stable scraper")

# ─── ENTRY ─────────────────────────────────────────

if __name__ == "__main__":
    run()