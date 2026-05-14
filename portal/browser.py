import logging
import os
from playwright.async_api import async_playwright

logger = logging.getLogger(__name__)

class BrowserManager:
    def __init__(self):
        self.playwright = None
        self.contexts = {}  # user_id -> context
        import asyncio
        self._start_lock = asyncio.Lock()

    async def start(self):
        async with self._start_lock:
            if not self.playwright:
                logger.info("Starting Playwright...")
                self.playwright = await async_playwright().start()

    async def get_context(self, user_id: str, headless: bool = True):
        if not self.playwright:
            await self.start()
            
        if user_id in self.contexts:
            context = self.contexts[user_id]
            try:
                # Defensive check: verify if the context is still alive
                _ = context.pages
                return context
            except Exception:
                logger.info(f"Cached context for {user_id} is closed. Removing from cache.")
                del self.contexts[user_id]
                
        user_data_dir = os.path.abspath(f"profiles/{user_id}")
        os.makedirs(user_data_dir, exist_ok=True)
        
        args = ["--disable-blink-features=AutomationControlled"]
        
        # If the caller requests headless mode (background automation), we actually force 
        # headless=False to bypass Cloudflare, but run it off-screen so it doesn't disturb the host.
        if headless:
            args.append("--window-position=-32000,-32000")
            
        logger.info(f"Launching persistent context for user {user_id} (requested_headless={headless}, actual_headless=False). Path: {user_data_dir}")
        context = await self.playwright.chromium.launch_persistent_context(
            user_data_dir=user_data_dir,
            channel="chrome",
            headless=False,  # ALWAYS False to bypass anti-bot
            args=args
        )
        self.contexts[user_id] = context
        return context

    async def stop(self):
        logger.info("Stopping Playwright...")
        for ctx in self.contexts.values():
            await ctx.close()
        self.contexts.clear()
        
        if self.playwright:
            await self.playwright.stop()
            self.playwright = None

    async def new_page(self, user_id: str):
        context = await self.get_context(user_id)
        # Persistent context always has at least one default page
        pages = context.pages
        if pages:
            # We just create a new page for fresh state, or could reuse the first page.
            # Using new_page() is cleaner to ensure isolated navigation, but might leak pages
            # if caller forgets to close. The caller should explicitly call await page.close()
            pass
        return await context.new_page()

    async def close_context(self, user_id: str):
        if user_id in self.contexts:
            await self.contexts[user_id].close()
            del self.contexts[user_id]
            import asyncio
            await asyncio.sleep(1)  # Ensure process fully unlocks profile

# Global browser manager instance
browser_manager = BrowserManager()
