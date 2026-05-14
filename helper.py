import os
import sys
import json
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright

# Load environment variables
load_dotenv()

PORTAL_URL = os.getenv("PORTAL_URL", "https://ums.lpu.in/lpuums/")
DASHBOARD_URL = "https://ums.lpu.in/lpuums/StudentDashboard.aspx"
LEAVE_URL = "https://ums.lpu.in/lpuums/frmStudentHostelLeaveApplicationTermWise.aspx"
SESSION_DIR = "sessions"
SESSION_FILE = os.path.join(SESSION_DIR, "state.json")

# Ensure session directory exists
os.makedirs(SESSION_DIR, exist_ok=True)

SELECTOR_HELPER_JS = """
document.addEventListener('click', function(event) {
    if (!event.isTrusted) return; // Ignore programmatic clicks
    
    // Simple logic to generate a unique-ish selector
    let el = event.target;
    let selector = el.tagName.toLowerCase();
    if (el.id) {
        selector += '#' + el.id;
    } else if (el.className && typeof el.className === 'string') {
        selector += '.' + el.className.trim().replace(/\\s+/g, '.');
    }
    
    // Print to python console
    console.log("CLICKED ELEMENT SELECTOR: " + selector);
    console.log("TEXT CONTENT: " + el.innerText.trim().substring(0, 50));
});
"""

def main():
    print("=== College Assistant Selector Helper ===")
    print("Note: This script is ONLY for finding CSS selectors using your authenticated session.")
    print("=========================================")
    
    if not os.path.exists(SESSION_FILE):
        print(f"\\n❌ ERROR: No saved session found at {SESSION_FILE}!")
        print("You must run 'python import_cookies.py my_cookies.txt' first to authenticate.")
        sys.exit(1)

    with sync_playwright() as p:
        print("[LOG] Launching Playwright Chromium...")
        browser = p.chromium.launch(headless=False)
        
        print(f"[LOG] loading state.json from: {SESSION_FILE}")
        try:
            context = browser.new_context(storage_state=SESSION_FILE)
            print("[LOG] session loaded successfully")
        except Exception as e:
            print(f"❌ Failed to load session state: {e}")
            browser.close()
            sys.exit(1)
            
        page = context.new_page()
        
        # Route console messages to python terminal
        page.on("console", lambda msg: print(f"[Browser] {msg.text}") if "CLICKED ELEMENT" in msg.text or "TEXT CONTENT" in msg.text else None)
        
        # Inject our selector helper script on every new page load
        context.add_init_script(SELECTOR_HELPER_JS)
        
        try:
            print(f"[LOG] Navigating directly to Leave Form: {LEAVE_URL}")
            page.goto(LEAVE_URL, wait_until="domcontentloaded")
            page.wait_for_timeout(5000) # Wait to see if it redirects
            
            current_url = page.url
            print(f"[LOG] current URL after opening portal: {current_url}")
            
            if "login" in current_url.lower() or "signin" in current_url.lower() or "turnstile" in current_url.lower():
                print("\n❌ SESSION EXPIRED OR INVALID")
                print("You were redirected back to a login/verification page.")
                print("Please export fresh cookies from Chrome and run import_cookies.py again.")
            else:
                print("\n✅ AUTHENTICATED SESSION ACTIVE")
                print("Dashboard loaded successfully.")
                
                print("\n=== DOM DEBUG INFO ===")
                frames = page.frames
                print(f"Total frames: {len(frames)}")
                for f in frames:
                    print(f"Frame URL: {f.url}")
                    try:
                        print(f"Frame name: {f.name}")
                        select_count = f.locator("select").count()
                        print(f"Select count in this frame: {select_count}")
                    except Exception as e:
                        print(f"Error inspecting frame: {e}")
                print("======================")
                
        except Exception as e:
            print(f"Failed to load dashboard: {e}")

        # Wait indefinitely for user to inspect
        print("\n[!] Browser is open. Click around the page to see CSS selectors printed here.")
        print("Press Ctrl+C in this terminal when you are done to close the browser.")
        try:
            page.wait_for_timeout(999999999)
        except KeyboardInterrupt:
            pass
        finally:
            print("Closing browser...")
            browser.close()

if __name__ == "__main__":
    main()
