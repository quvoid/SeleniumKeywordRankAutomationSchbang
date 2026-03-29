# SEO Keyword Rank Tracker (Selenium)

Automated tool to search keywords on Google (India) and track ranking for a specific domain. Results are saved directly to a Google Sheet.

## 🚀 Features
- **Anti-Bot**: Uses `undetected-chromedriver` and human-like delays to avoid CAPTCHAs.
- **Google Sheets Integration**: Automatically reads keywords from and writes ranks to your sheet.
- **India-Specific**: Uses `google.co.in` and `gl=in` for accurate local rankings.
- **Smart Captcha Handling**: Includes a "Wait/Cool-down" mode if Google blocks you.

## 🛠️ Setup

1. **Clone the repository**
   ```bash
   git clone https://github.com/quvoid/SeleniumKeywordRankAutomationSchbang.git
   cd SeleniumKeywordRankAutomationSchbang
   ```

2. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

3. **Google Cloud Setup**
   - Create a project in [Google Cloud Console](https://console.cloud.google.com/).
   - Enable **Google Sheets API**.
   - Create a **Service Account**, download the JSON key, and rename it to `service_account.json` in this folder.
   - Share your Google Sheet with the Service Account email (Editor access).

4. **Configuration**
   - Copy `.env.example` to `.env`.
   - Update `SHEET_ID`, `SHEET_TAB`, and `TARGET_DOMAIN` in `.env`.

## 📈 Usage
Run the script:
```bash
python rank_tracker.py
```
You will be prompted to enter a row number to start from (useful for resuming after breaks).

## ⚠️ Important Note
Google monitors automated scraping closely. If you start seeing CAPTCHAs frequently:
- Use the **[W] Wait** option in the terminal to pause for 5 minutes.
- Increase the delays in the code if needed.
- Avoid running more than 50-60 keywords in a single session.
