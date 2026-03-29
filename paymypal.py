import time
import random
import logging
import zipfile
import os
from datetime import datetime, timezone
from urllib.parse import urlparse, quote_plus

import gspread
from google.oauth2 import service_account

import undetected_chromedriver as uc
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.action_chains import ActionChains

# ─── CONFIG ─────────────────────────────────────────

SHEETS_ID         = "17PWs8pVJu01_ksNmnTAhjBrOCQbPZznqCBHaxNrsIEg"
SERVICE_ACCOUNT_FILE = "service_account.json"
TARGET_DOMAIN     = "5paisa.com"
SHEET_TAB         = "Sheet5"

WRITE_BATCH_SIZE  = 50
RESTART_EVERY     = 3        # ⬅ restart browser every N keywords (lower = safer)
MAX_PAGES         = 10       # how many Google pages to scan per keyword

# 🔥 PROXY DETAILS
PROXY_HOST = "proxy_host"
PROXY_PORT = 1234
PROXY_USER = "proxy_user"
PROXY_PASS = "proxy_pass"

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

logging.basicConfig(level=logging.INFO)

# ─── REALISTIC USER AGENTS ──────────────────────────

USER_AGENTS = [
    # Chrome on Windows
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.6261.112 Safari/537.36",
    # Chrome on Mac
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 13_4) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
    # Edge on Windows
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 Edg/124.0.0.0",
]

WINDOW_SIZES = [
    (1366, 768), (1440, 900), (1536, 864),
    (1600, 900), (1920, 1080), (1280, 800),
]

# ─── GOOGLE SHEETS ──────────────────────────────────

def get_sheet():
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

# ─── PROXY EXTENSION ────────────────────────────────

def create_proxy_auth_extension(host, port, user, password):
    manifest = """{
        "version": "1.0",
        "manifest_version": 2,
        "name": "ProxyAuth",
        "permissions": [
            "proxy","tabs","unlimitedStorage","storage",
            "<all_urls>","webRequest","webRequestBlocking"
        ],
        "background": { "scripts": ["background.js"] }
    }"""

    background = f"""
    var config = {{
        mode: "fixed_servers",
        rules: {{
            singleProxy: {{ scheme: "http", host: "{host}", port: {port} }},
            bypassList: ["localhost"]
        }}
    }};
    chrome.proxy.settings.set({{value: config, scope: "regular"}}, function(){{}});
    chrome.webRequest.onAuthRequired.addListener(
        function(details) {{
            return {{ authCredentials: {{ username: "{user}", password: "{password}" }} }};
        }},
        {{urls: ["<all_urls>"]}},
        ["blocking"]
    );
    """

    plugin_file = "proxy_auth_plugin.zip"
    with zipfile.ZipFile(plugin_file, "w") as zp:
        zp.writestr("manifest.json", manifest)
        zp.writestr("background.js", background)
    return plugin_file

# ─── DRIVER ─────────────────────────────────────────

def create_driver():
    ua      = random.choice(USER_AGENTS)
    w, h    = random.choice(WINDOW_SIZES)

    options = uc.ChromeOptions()

    # ── Stealth flags ──────────────────────────────
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument("--disable-infobars")
    options.add_argument("--disable-extensions-except=proxy_auth_plugin.zip")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument(f"--window-size={w},{h}")
    options.add_argument(f"--user-agent={ua}")

    # ── Language / locale (look like Indian user) ──
    options.add_argument("--lang=en-IN")
    options.add_argument("--accept-lang=en-IN,en;q=0.9,hi;q=0.8")


    # ── Proxy ──────────────────────────────────────
    plugin = create_proxy_auth_extension(PROXY_HOST, PROXY_PORT, PROXY_USER, PROXY_PASS)
    options.add_extension(plugin)

    driver = uc.Chrome(options=options, version_main=146)

    # ── Patch navigator.webdriver = false ──────────
    driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {
        "source": """
            Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
            Object.defineProperty(navigator, 'languages', { get: () => ['en-IN', 'en'] });
            Object.defineProperty(navigator, 'plugins',   { get: () => [1,2,3,4,5] });
            window.chrome = { runtime: {} };
        """
    })

    return driver

# ─── HUMAN-LIKE MOUSE MOVEMENT ──────────────────────

def human_move(driver, element=None):
    """Wiggle mouse randomly, optionally toward an element."""
    actions = ActionChains(driver)
    for _ in range(random.randint(2, 5)):
        actions.move_by_offset(random.randint(-20, 20), random.randint(-10, 10))
    if element:
        actions.move_to_element(element)
    actions.perform()

# ─── HUMAN-LIKE DELAY ───────────────────────────────

def human_sleep(min_s=2.0, max_s=5.0):
    """Sleep with micro-jitter to avoid fixed-interval detection."""
    base  = random.uniform(min_s, max_s)
    jitter = random.gauss(0, 0.3)
    time.sleep(max(0.5, base + jitter))

# ─── CAPTCHA DETECTION & HANDLING ───────────────────

def is_captcha_page(driver):
    url = driver.current_url.lower()
    src = driver.page_source.lower()
    triggers = [
        "sorry/index", "captcha", "recaptcha",
        "unusual traffic", "not a robot",
        "detected unusual", "automated queries",
    ]
    return any(t in url or t in src for t in triggers)

def handle_captcha(driver, keyword):
    """
    Returns True  → CAPTCHA solved / skipped, safe to continue.
    Returns False → gave up after retries.
    """
    if not is_captcha_page(driver):
        return True

    print("\n🚨 CAPTCHA DETECTED")
    print("   Options:")
    print("   [1] Solve manually in the browser, then press ENTER")
    print("   [2] Skip this keyword (press S + ENTER)")
    print("   [3] Quit script      (press Q + ENTER)")

    choice = input("👉 ").strip().lower()

    if choice == "s":
        print(f"⏭  Skipping keyword: {keyword}")
        return False
    elif choice == "q":
        print("🛑 Quitting...")
        raise SystemExit(0)
    else:
        # User says they solved it — verify
        if is_captcha_page(driver):
            print("⚠️  Still looks like CAPTCHA. Press ENTER again when done.")
            input()
        return not is_captcha_page(driver)

# ─── SCRAPER ────────────────────────────────────────

def scrape_keyword(driver, keyword):
    try:
        print(f"\n🔍 Searching: {keyword}")

        # ── Open Google via direct URL (no search bar typing) ──
        query = quote_plus(keyword)
        url   = f"https://www.google.com/search?q={query}&hl=en&gl=in&pws=0&num=10"
        driver.get(url)

        # ── Random pre-action pause ──────────────────
        human_sleep(3, 6)

        # ── CAPTCHA check ────────────────────────────
        if not handle_captcha(driver, keyword):
            return "Skipped", "-", "—"

        # ── Wait for results ─────────────────────────
        try:
            WebDriverWait(driver, 12).until(
                EC.presence_of_element_located((By.XPATH, "//a[h3]"))
            )
        except Exception:
            print("⚠️  No results found or page failed to load.")
            return "No results", "-", "—"

        seo_rank = 0
        page     = 1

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
                    return seo_rank, page, href

                if seo_rank >= 100:
                    return ">100", ">10", "—"

            # ── Try next page ────────────────────────
            try:
                next_btn = WebDriverWait(driver, 6).until(
                    EC.element_to_be_clickable((By.ID, "pnnext"))
                )
                human_move(driver, next_btn)
                human_sleep(1, 2)
                next_btn.click()
                page += 1
                human_sleep(3, 7)

                if is_captcha_page(driver):
                    if not handle_captcha(driver, keyword):
                        return "Skipped", "-", "—"
            except Exception:
                break  # no next page

        return "Not found", f">{MAX_PAGES}", "—"

    except SystemExit:
        raise
    except Exception as e:
        print(f"❌ ERROR for '{keyword}': {e}")
        return "Error", "-", "—"

# ─── MAIN ───────────────────────────────────────────

def run():
    sheet    = get_sheet()
    ws       = sheet.worksheet(SHEET_TAB)
    keywords = read_keywords(sheet)

    print(f"📋 Total keywords: {len(keywords)}")

    driver = create_driver()
    buffer = []

    # ── One-time: land on Google to set cookies ──
    driver.get("https://www.google.com")
    human_sleep(3, 6)

    try:
        for i, (row, keyword) in enumerate(keywords, 1):

            # 🔄 Restart browser periodically (fresh session / new proxy IP)
            if i > 1 and (i - 1) % RESTART_EVERY == 0:
                print(f"\n🔄 Restarting browser at keyword #{i} (fresh session)...")
                driver.quit()
                time.sleep(random.uniform(5, 12))
                driver = create_driver()
                driver.get("https://www.google.com")
                human_sleep(3, 6)

            print(f"\n[{i}/{len(keywords)}] — Row {row}")

            result = scrape_keyword(driver, keyword)
            buffer.append((row, *result))
            print(f"  Result → {result}")

            # Flush buffer to Sheets
            if len(buffer) >= WRITE_BATCH_SIZE:
                write_bulk(ws, buffer)
                buffer.clear()

            # ── Inter-keyword delay (most important anti-bot measure) ──
            delay = random.uniform(8, 18)
            print(f"  ⏳ Waiting {delay:.1f}s before next keyword...")
            time.sleep(delay)

    finally:
        driver.quit()

    if buffer:
        write_bulk(ws, buffer)

    print("\n✅ ALL DONE")

# ─── ENTRY ──────────────────────────────────────────

if __name__ == "__main__":
    run()