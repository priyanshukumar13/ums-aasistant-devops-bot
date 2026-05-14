import logging
from telegram import Update
from telegram.ext import ContextTypes
from portal.actions import get_timetable
from portal.browser import browser_manager
from playwright.async_api import async_playwright
import os

logger = logging.getLogger(__name__)

async def handle_onboarding(message, user_id: str) -> bool:
    """Automatically launch a visible browser for one-time manual login."""
    logger.info(f"Triggering automatic onboarding for user {user_id}.")
    
    await message.edit_text(
        "Your UMS session is not connected yet.\n"
        "A browser window has been opened.\n"
        "Please login once to continue."
    )
    
    try:
        # 1. FORCE CLOSE any existing background/off-screen context first.
        # This ensures that get_context(..., headless=False) creates a fresh visible window.
        logger.info(f"Ensuring existing context is closed for {user_id} before onboarding...")
        await browser_manager.close_context(user_id)
        
        # 2. Request a completely NEW visible context
        ctx = await browser_manager.get_context(user_id, headless=False)
        
        # 3. Create a NEW page from the fresh context
        page = await ctx.new_page()
        
        await page.goto("https://ums.lpu.in/lpuums/")
        
        # Wait for user to login and reach the dashboard
        await page.wait_for_url("**/StudentDashboard.aspx*", timeout=300000)
        
        logger.info(f"Dashboard detected during onboarding! Current URL: {page.url}")
        
        # Wait additional 5 seconds to ensure auth state (cookies/localStorage) is flushed to disk
        logger.info("Waiting 5 seconds for auth cookies and storage to persist...")
        import asyncio
        await asyncio.sleep(5)
        
        await message.reply_text("✅ Login successful! You can now use the bot.")
        logger.info("Onboarding flow completed successfully. KEEPING context alive for future use.")
        
        # Close the manual login page to clean up, but KEEP the context/browser alive
        await page.close()
        return True
        
    except Exception as e:
        logger.error(f"Error during onboarding: {e}")
        await message.reply_text(f"❌ Failed to login: {str(e)}")
        # If login failed, we should probably close the context to allow a fresh retry
        await browser_manager.close_context(user_id)
        return False

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Send a message when the command /start is issued."""
    logger.info(f"User {update.effective_user.id} issued /start command.")
    await update.message.reply_text(
        "👋 Welcome to your College Assistant Bot!\n\n"
        "Available commands:\n"
        "/timetable - Get your full weekly timetable\n"
        "/today - Get only today's schedule\n"
        "/next - See your next upcoming class\n"
    )

async def timetable_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Fetch and send the full timetable."""
    logger.info(f"User {update.effective_user.id} issued /timetable command.")
    
    waiting_msg = await update.message.reply_text("⏳ Fetching your full timetable, please wait...")
    
    try:
        user_id = str(update.effective_user.id)
        result = await get_timetable(user_id=user_id, mode="all")
        logger.info(f"Timetable response length: {len(result) if result else 0}")
        if not result or not result.strip():
            result = "Timetable loaded but no classes were parsed."
            
        await waiting_msg.edit_text(result, parse_mode='Markdown')
    except Exception as e:
        if str(e) == "SESSION_EXPIRED":
            success = await handle_onboarding(waiting_msg, user_id)
            if success:
                logger.info(f"Onboarding successful. Automatically retrying timetable_command for user {user_id}.")
                return await timetable_command(update, context)
        else:
            await waiting_msg.edit_text(f"❌ Error: {str(e)}")

async def today_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Fetch and send today's timetable."""
    logger.info(f"User {update.effective_user.id} issued /today command.")
    
    waiting_msg = await update.message.reply_text("⏳ Fetching today's schedule, please wait...")
    
    try:
        user_id = str(update.effective_user.id)
        result = await get_timetable(user_id=user_id, mode="today")
        logger.info(f"Today schedule response length: {len(result) if result else 0}")
        if not result or not result.strip():
            result = "Schedule loaded but no classes were found for today."
            
        await waiting_msg.edit_text(result, parse_mode='Markdown')
    except Exception as e:
        if str(e) == "SESSION_EXPIRED":
            success = await handle_onboarding(waiting_msg, user_id)
            if success:
                logger.info(f"Onboarding successful. Automatically retrying today_command for user {user_id}.")
                return await today_command(update, context)
        else:
            await waiting_msg.edit_text(f"❌ Error: {str(e)}")

async def next_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Fetch and send the next class."""
    logger.info(f"User {update.effective_user.id} issued /next command.")
    
    waiting_msg = await update.message.reply_text("⏳ Checking your upcoming classes...")
    
    try:
        user_id = str(update.effective_user.id)
        result = await get_timetable(user_id=user_id, mode="next")
        logger.info(f"Next class response length: {len(result) if result else 0}")
        if not result or not result.strip():
            result = "Checked for next class but could not find any schedule."
            
        await waiting_msg.edit_text(result, parse_mode='Markdown')
    except Exception as e:
        if str(e) == "SESSION_EXPIRED":
            success = await handle_onboarding(waiting_msg, user_id)
            if success:
                logger.info(f"Onboarding successful. Automatically retrying next_command for user {user_id}.")
                return await next_command(update, context)
        else:
            await waiting_msg.edit_text(f"❌ Error: {str(e)}")

async def refreshsession_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Launch a visible browser for manual login and session refresh."""
    user_id = str(update.effective_user.id)
    logger.info(f"User {user_id} issued /refreshsession command.")
    
    msg = await update.message.reply_text("⏳ Preparing session refresh...")
    await handle_onboarding(msg, user_id)
