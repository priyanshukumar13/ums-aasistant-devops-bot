# How to Export and Import Your Browser Session

To bypass Cloudflare Turnstile entirely and capture secure HttpOnly cookies, you will log into your university portal normally on Chrome, copy the raw cookie table from DevTools, and transfer it into Playwright.

## Step 1: Log in normally
1. Open your regular web browser (Chrome, Edge, Brave, etc.).
2. Navigate to your university portal (`https://ums.lpu.in/lpuums/`).
3. Log in with your credentials and complete the Cloudflare Turnstile verification.

## Step 2: Export Cookies via DevTools
You must use Chrome DevTools to capture `HttpOnly` and `Secure` session cookies, which regular extensions often miss.

1. While on the portal dashboard (after logging in), press `F12` (or `Ctrl+Shift+I`) to open Developer Tools.
2. Go to the **Application** tab. (If you don't see it, click the `>>` arrows at the top of DevTools).
3. In the left sidebar, under **Storage**, expand **Cookies** and click on `https://ums.lpu.in`.
4. You will see a table of cookies on the right (with columns like Name, Value, Domain, Path, etc.).
5. **Click on any row** in the table, then press **`Ctrl + A`** to select all rows.
6. Press **`Ctrl + C`** to copy the raw table data.
7. Create a new text file in this project directory named `my_cookies.txt`.
8. Paste the copied data into `my_cookies.txt` and save it.

## Step 3: Import into the Bot
Once you have saved your cookies to `my_cookies.txt`:

1. Open your terminal in this directory.
2. Run the import script:
   ```bash
   python import_cookies.py my_cookies.txt
   ```
3. The script will parse the raw table, verify important cookies (like `cf_clearance` and `ASP.NET_SessionId`), open a Playwright browser, and navigate to the portal to verify that you are logged in.
4. If successful, it automatically generates the `sessions/state.json` file.

## Step 4: Use the Bot
You are done! 
Your Telegram bot (and `helper.py`) will now automatically use `sessions/state.json` to stay logged in without ever triggering Cloudflare's bot detection.
