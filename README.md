# College Assistant Telegram Bot (Phase 1)

A Telegram bot to automate retrieving your college timetable using Playwright and Python.

## Prerequisites
- Python 3.9+
- A Telegram Bot Token (from [@BotFather](https://t.me/BotFather))

## Installation

1. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   playwright install chromium
   ```

2. **Configure Environment:**
   Copy `.env.example` to `.env` and fill in your details:
   ```bash
   cp .env.example .env
   ```
   Open `.env` and set:
   - `TELEGRAM_TOKEN`: Your bot token from BotFather.
   - `PORTAL_URL`: The URL to your university portal (default is https://ums.lpu.in/lpuums/).

## Usage

### Step 1: Save Login Session and Find Selectors
Before running the bot, you need to manually log in to the portal once so the bot can save your session cookies (bypassing captchas).

Run the helper script:
```bash
python helper.py
```

1. A Chromium browser window will open.
2. Manually log in to your portal.
3. **Selector Helper:** As you click around the page, the terminal will print out suggested CSS selectors for the elements you click. Use this to find the selectors for the timetable menu, rows, and columns!
4. Navigate to the timetable page.
5. Once logged in and on the correct page (and after noting down any selectors), **press ENTER in the terminal**.
6. The session will be saved to `sessions/state.json`. The bot will use this session automatically.

### Step 2: Update Selectors in Code
Open `portal/actions.py` and search for `# TODO: Replace with your university selector`. 
Replace the placeholder CSS selectors with the ones you found using the `helper.py` script.

Specifically, you need:
1. `timetable_menu_selector`: (Optional) If you need to click a menu to open the timetable.
2. `timetable_row_selector`: The selector for each row in the timetable table.
3. `.time_col` and `.subject_col`: Selectors *inside* each row to get the time and subject text.

### Step 3: Run the Bot
Start the Telegram bot:
```bash
python bot.py
```

Send `/start` to your bot on Telegram, then use `/timetable` to test the extraction!
