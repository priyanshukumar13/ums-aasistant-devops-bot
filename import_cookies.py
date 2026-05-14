import os
import sys
import json
import datetime
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright

load_dotenv()

PORTAL_URL = os.getenv("PORTAL_URL", "https://ums.lpu.in/lpuums/")
SESSION_DIR = "sessions"
STATE_FILE = os.path.join(SESSION_DIR, "state.json")

def parse_devtools_cookies(raw_text):
    lines = raw_text.strip().split('\n')
    valid_cookies = []
    important_cookies = []
    
    for line in lines:
        parts = line.split('\t')
        # Typical DevTools columns: Name, Value, Domain, Path, Expires, Size, HttpOnly, Secure, SameSite, PartitionKey...
        if len(parts) < 4:
            continue
            
        name = parts[0].strip()
        value = parts[1].strip()
        domain = parts[2].strip()
        path = parts[3].strip()
        
        # Skip header row if copied
        if not name or name.lower() == "name":
            continue
            
        cookie = {
            "name": name,
            "value": value,
            "domain": domain,
            "path": path
        }
        
        # Expires
        if len(parts) > 4:
            expires = parts[4].strip()
            if expires and expires.lower() != "session":
                try:
                    if 'T' in expires:
                        # e.g., 2024-05-11T00:09:36.000Z
                        dt = datetime.datetime.fromisoformat(expires.replace('Z', '+00:00'))
                        cookie["expires"] = dt.timestamp()
                except Exception:
                    pass
        
        # HttpOnly
        if len(parts) > 6:
            cookie["httpOnly"] = '✓' in parts[6] or 'true' in parts[6].lower()
            
        # Secure
        if len(parts) > 7:
            cookie["secure"] = '✓' in parts[7] or 'true' in parts[7].lower()
            
        # SameSite
        if len(parts) > 8:
            same_site = parts[8].strip()
            if same_site and same_site.lower() in ["strict", "lax", "none"]:
                cookie["sameSite"] = same_site.capitalize()
                
        valid_cookies.append(cookie)
        
        # Detect important authentication cookies
        name_lower = name.lower()
        if name_lower in ["cf_clearance", "asp.net_sessionid"] or "auth" in name_lower or "session" in name_lower:
            important_cookies.append(name)
            
    return valid_cookies, important_cookies

def main():
    if len(sys.argv) < 2:
        print("Usage: python import_cookies.py <path_to_raw_cookies.txt>")
        sys.exit(1)
        
    cookies_file = sys.argv[1]
    
    if not os.path.exists(cookies_file):
        print(f"Error: File not found - {cookies_file}")
        sys.exit(1)
        
    try:
        with open(cookies_file, 'r', encoding='utf-8') as f:
            raw_text = f.read()
            
        if raw_text.strip().startswith('[') or raw_text.strip().startswith('{'):
            print("❌ Error: It looks like you provided a JSON file.")
            print("Please copy the RAW table from DevTools as a plain text file, not JSON.")
            sys.exit(1)
            
        valid_cookies, important_cookies = parse_devtools_cookies(raw_text)
    except Exception as e:
        print(f"Error parsing cookies: {e}")
        sys.exit(1)

    if not valid_cookies:
        print("❌ No valid cookies found. Ensure you copied the table from Chrome DevTools Application tab correctly.")
        sys.exit(1)

    print(f"Found {len(valid_cookies)} total cookies.")
    if important_cookies:
        print(f"✅ Found important auth/session cookies: {', '.join(important_cookies)}")
    else:
        print("⚠️ Warning: Could not find obvious session/auth cookies (like cf_clearance or ASP.NET_SessionId). Verification might fail.")

    os.makedirs(SESSION_DIR, exist_ok=True)

    print("Initializing Playwright to verify cookies...")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False, slow_mo=500)
        context = browser.new_context()
        
        try:
            context.add_cookies(valid_cookies)
            print("Cookies successfully loaded into browser context.")
        except Exception as e:
            print(f"Failed to load cookies into Playwright: {e}")
            browser.close()
            sys.exit(1)
            
        page = context.new_page()
        print(f"Navigating to {PORTAL_URL} to verify session...")
        
        try:
            page.goto(PORTAL_URL, wait_until="domcontentloaded")
            # Wait to let page redirect or Cloudflare check process
            page.wait_for_timeout(5000) 
            
            current_url = page.url
            print(f"\nCurrent URL after loading: {current_url}")
            
            if "login" in current_url.lower() or "signin" in current_url.lower() or "turnstile" in current_url.lower():
                print("❌ VERIFICATION FAILED: You are not logged in. The cookies might be invalid, expired, or missing.")
            else:
                print("✅ VERIFICATION SUCCESS: You seem to be successfully logged in!")
                context.storage_state(path=STATE_FILE)
                print(f"Session state successfully saved to: {os.path.abspath(STATE_FILE)}")
                
        except Exception as e:
            print(f"❌ Error during validation: {e}")
            
        finally:
            print("Closing browser...")
            browser.close()

if __name__ == "__main__":
    main()
