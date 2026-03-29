import os
import time
import random
import logging
from datetime import datetime, timezone
from urllib.parse import urlparse, quote_plus

import gspread
from google.oauth2 import service_account
from dotenv import load_dotenv

import undetected_chromedriver as uc
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.action_chains import ActionChains

# Load environment variables from .env file
load_dotenv()

# ─── CONFIG ─────────────────────────────────────────

SHEETS_ID            = os.getenv("SHEETS_ID", "17PWs8pVJu01_ksNmnTAhjBrOCQbPZznqCBHaxNrsIEg")
SERVICE_ACCOUNT_FILE = os.getenv("SERVICE_ACCOUNT_FILE", "service_account.json")
TARGET_DOMAIN        = os.getenv("TARGET_DOMAIN", "5paisa.com")
SHEET_TAB            = os.getenv("SHEET_TAB", "Sheet5")

WRITE_BATCH_SIZE     = 5
MAX_PAGES            = 10

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

logging.basicConfig(level=logging.INFO)

# ─── REALISTIC USER AGENTS ──────────────────────────

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.6261.112 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 13_4) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 Edg/124.0.0.0",
]

WINDOW_SIZES = [
    (1366, 768), (1440, 900), (1536, 864),
    (1600, 900), (1920, 1080), (1280, 800),
]

# ─── GOOGLE SHEETS ──────────────────────────────────

def get_sheet():
    if not os.path.exists(SERVICE_ACCOUNT_FILE):
        raise FileNotFoundError(f"Service account file '{SERVICE_ACCOUNT_FILE}' not found. Please ensure it is in the project directory.")
    
    creds = service_account.Credentials.from_service_account_file(
        SERVICE_ACCOUNT_FILE, scopes=SCOPES
    )
    return gspread.authorize(creds).open_by_key(SHEETS_ID)

def read_keywords(sheet):
    ws = sheet.worksheet(SHEET_TAB)
    col = ws.col_values(1)
    return [(i + 1, v.strip()) for i, v in enumerate(col) if i != 0 and v.strip()]

def write_bulk(ws, data):
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    updates = []
    for row, seo, page, url in data:
        updates.append({"range": f"B{row}:E{row}", "values": [[seo, page, url, now]]})
    if updates:
        ws.batch_update(updates)
        print(f"📤 Written {len(updates)} rows")

# ─── DRIVER ─────────────────────────────────────────

def create_driver():
    ua   = random.choice(USER_AGENTS)
    w, h = random.choice(WINDOW_SIZES)

    options = uc.ChromeOptions()
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument("--disable-infobars")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-application-cache")
    options.add_argument("--disable-cache")
    options.add_argument("--disk-cache-size=0")
    options.add_argument(f"--window-size={w},{h}")
    options.add_argument(f"--user-agent={ua}")
    options.add_argument("--lang=en-IN")
    options.add_argument("--accept-lang=en-IN,en;q=0.9,hi;q=0.8")

    # Force version_main=146 for stability on specific user systems
    driver = uc.Chrome(options=options, version_main=146)

    time.sleep(2)
    handles = driver.window_handles
    if handles:
        driver.switch_to.window(handles[-1])

    for attempt in range(3):
        try:
            driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {
                "source": """
                    Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
                    Object.defineProperty(navigator, 'languages', { get: () => ['en-IN', 'en'] });
                    Object.defineProperty(navigator, 'plugins',   { get: () => [1,2,3,4,5] });
                    window.chrome = { runtime: {} };
                """
            })
            break
        except Exception:
            time.sleep(2)

    print("🌐 Using your original IP (no proxy)")
    return driver

# ─── HELPERS ────────────────────────────────────────

def human_move(driver, element=None):
    actions = ActionChains(driver)
    for _ in range(random.randint(2, 5)):
        actions.move_by_offset(random.randint(-20, 20), random.randint(-10, 10))
    if element:
        actions.move_to_element(element)
    actions.perform()

def human_sleep(min_s=2.0, max_s=5.0):
    base   = random.uniform(min_s, max_s)
    jitter = random.gauss(0, 0.3)
    time.sleep(max(0.5, base + jitter))

def is_captcha_page(driver):
    try:
        url = driver.current_url.lower()
        src = driver.page_source.lower()
        title = driver.title.lower()
    except Exception:
        return False
    # 403 Forbidden page or explicit CAPTCHA/Error pages
    if "403" in title or "forbidden" in title:
        return True
    triggers = [
        "sorry/index", "captcha", "recaptcha",
        "unusual traffic", "not a robot",
        "detected unusual", "automated queries",
        "error 403", "that's an error",
    ]
    return any(t in url or t in src for t in triggers)

# ─── CAPTCHA HANDLER ────────────────────────────────

def handle_captcha(driver, keyword):
    if not is_captcha_page(driver):
        return "ok"

    print("\n" + "="*55)
    print(f"🚨 BOT CHECK detected  →  keyword: [{keyword}]")
    print("="*55)
    print("  Please solve the CAPTCHA in the browser window.")
    print("  Once done, come back here and choose:")
    print()
    print("  [ENTER]  I solved it — continue")
    print("  [W]      Wait / cool-down (auto-resumes after 5 min)")
    print("  [S]      Skip this keyword")
    print("  [Q]      Quit script")
    print("="*55)

    choice = input("👉 Your choice: ").strip().lower()

    if choice == "q":
        print("🛑 Quitting...")
        raise SystemExit(0)

    if choice == "s":
        print(f"⏭  Skipping: {keyword}")
        return "skip"

    if choice == "w":
        wait_mins = 5
        print(f"⏳ Cooling down for {wait_mins} minutes — Google should unblock after this...")
        for remaining in range(wait_mins * 60, 0, -15):
            print(f"   ⏱  {remaining}s remaining...", end="\r")
            time.sleep(15)
        print("\n  ⏰ Cool-down done! Checking if CAPTCHA is gone...")
        if not is_captcha_page(driver):
            print("✅ Good to go! Resuming...\n")
            return "ok"
        # Still blocked — ask one more time
        print("⚠️  Still showing CAPTCHA. Solve it manually or press S to skip.")
        again = input("👉 (ENTER to continue / S to skip): ").strip().lower()
        if again == "s":
            return "skip"
        time.sleep(2)
        if is_captcha_page(driver):
            print("❌ Still blocked — skipping keyword.")
            return "skip"
        return "ok"

    # ENTER — user claims they solved it
    time.sleep(1)
    if not is_captcha_page(driver):
        print("✅ CAPTCHA solved! Resuming...\n")
        return "ok"

    print("⚠️  Still seeing CAPTCHA. Solve it and press ENTER, or type S to skip.")
    again = input("👉 ").strip().lower()
    if again == "s":
        return "skip"

    time.sleep(2)
    if is_captcha_page(driver):
        print("❌ Still blocked — skipping keyword.")
        return "skip"

    print("✅ CAPTCHA solved! Resuming...\n")
    return "ok"

# ─── BROWSER RESTART ────────────────────────────────

def safe_quit(driver):
    try:
        driver.quit()
    except OSError:
        pass  # WinError 6 — handle already closed, safe to ignore
    except Exception:
        pass

def restart_browser(driver):
    print("\n🔄 Restarting browser with fresh session...")
    safe_quit(driver)
    time.sleep(random.uniform(5, 10))
    new_driver = create_driver()
    new_driver.get("https://www.google.co.in")
    human_sleep(4, 7)
    print("✅ Browser restarted.\n")
    return new_driver

# ─── SCRAPER ────────────────────────────────────────

def scrape_keyword(driver, keyword):
    try:
        print(f"\n🔍 Searching: {keyword}")

        query    = quote_plus(keyword)
        seo_rank = 0
        page     = 1

        def load_page(pg):
            start = (pg - 1) * 10
            # Use google.co.in for accurate India rankings
            url = (
                f"https://www.google.co.in/search?q={query}"
                f"&hl=en&gl=in&num=10"
                + (f"&start={start}" if start > 0 else "")
            )
            driver.get(url)
            human_sleep(5, 10)

        load_page(page)

        if is_captcha_page(driver):
            action = handle_captcha(driver, keyword)
            if action == "skip":
                return driver, ("Skipped", "-", "—")

        try:
            WebDriverWait(driver, 12).until(
                EC.presence_of_element_located((By.XPATH, "//a[h3]"))
            )
        except Exception:
            print("⚠️  No results loaded.")
            return driver, ("No results", "-", "—")

        while page <= MAX_PAGES:

            results = driver.find_elements(By.XPATH, "//a[h3]")
            seen    = set()

            for r in results:
                try:
                    href = r.get_attribute("href")
                except Exception:
                    continue

                if not href or "google.com" in href:
                    continue
                if href in seen:
                    continue

                seen.add(href)
                seo_rank += 1

                print(f"  [Page {page}] Rank {seo_rank}: {urlparse(href).netloc}")

                if TARGET_DOMAIN in urlparse(href).netloc:
                    print(f"  ✅ FOUND at rank {seo_rank}, page {page}")
                    return driver, (seo_rank, page, href)

                if seo_rank >= 100:
                    return driver, (">100", ">10", "—")

            if page >= MAX_PAGES:
                break

            page += 1
            print(f"  ➡️  Going to page {page}...")
            load_page(page)

            if is_captcha_page(driver):
                action = handle_captcha(driver, keyword)
                if action == "skip":
                    return driver, ("Skipped", "-", "—")

            try:
                WebDriverWait(driver, 12).until(
                    EC.presence_of_element_located((By.XPATH, "//a[h3]"))
                )
            except Exception:
                print(f"⚠️  No results on page {page}, stopping.")
                break

        return driver, ("Not found", f">{MAX_PAGES}", "—")

    except SystemExit:
        raise
    except Exception as e:
        print(f"❌ ERROR for '{keyword}': {e}")
        return driver, ("Error", "-", "—")

# ─── MAIN ───────────────────────────────────────────

def run():
    sheet    = get_sheet()
    ws       = sheet.worksheet(SHEET_TAB)
    keywords = read_keywords(sheet)

    print(f"📋 Total keywords loaded: {len(keywords)}")
    print(f"   Row range: {keywords[0][0]} → {keywords[-1][0]}")

    # ── Custom start row ─────────────────────────────
    start_input = input("\n▶️  Start from which ROW number? (press ENTER for first row): ").strip()
    if start_input.isdigit():
        start_row = int(start_input)
        keywords  = [(r, kw) for r, kw in keywords if r >= start_row]
        print(f"   Resuming from row {start_row} — {len(keywords)} keywords remaining.\n")
    else:
        print(f"   Starting from the beginning.\n")

    driver = create_driver()
    buffer = []

    driver.get("https://www.google.co.in")
    human_sleep(4, 7)

    try:
        for i, (row, keyword) in enumerate(keywords, 1):

            print(f"\n[{i}/{len(keywords)}] — Sheet Row {row}")

            driver, result = scrape_keyword(driver, keyword)
            buffer.append((row, *result))
            print(f"  Result → {result}")

            if len(buffer) >= WRITE_BATCH_SIZE:
                write_bulk(ws, buffer)
                buffer.clear()

            # ── Inter-keyword delay ──────────────────
            if i % 10 == 0:
                long_break = random.uniform(90, 150)
                print(f"\n  ☕ Long break: {long_break:.0f}s (every 10 keywords)")
                time.sleep(long_break)
            elif i % 5 == 0:
                mid_break = random.uniform(40, 70)
                print(f"  ⏳ Mid break: {mid_break:.1f}s...")
                time.sleep(mid_break)
            else:
                delay = random.uniform(25, 45)
                print(f"  ⏳ Next keyword in {delay:.1f}s...")
                time.sleep(delay)

    finally:
        safe_quit(driver)

    if buffer:
        write_bulk(ws, buffer)

    print("\n✅ ALL DONE")

# ─── ENTRY ──────────────────────────────────────────

if __name__ == "__main__":
    run()
