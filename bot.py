import os
import logging
from dotenv import load_dotenv
from telegram.ext import Application, CommandHandler
from portal.browser import browser_manager
from commands.handlers import start_command, timetable_command, today_command, next_command, refreshsession_command
from commands.leave import get_leave_conversation_handler

# Enable logging
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)
# set higher logging level for httpx to avoid all GET and POST requests being logged
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

# Load environment variables
load_dotenv()
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")

def main() -> None:
    """Start the bot."""
    if not TELEGRAM_TOKEN or TELEGRAM_TOKEN == "your_telegram_bot_token_here":
        logger.error("TELEGRAM_TOKEN not found or not set in .env file!")
        return

    # Create the Application and pass it your bot's token.
    # Enable concurrent_updates to prevent one user's flow from blocking others.
    application = Application.builder().token(TELEGRAM_TOKEN).concurrent_updates(True).build()

    # on different commands - answer in Telegram
    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("timetable", timetable_command))
    application.add_handler(CommandHandler("today", today_command))
    application.add_handler(CommandHandler("next", next_command))
    application.add_handler(CommandHandler("refreshsession", refreshsession_command))
    
    # Register conversation handler for leave application
    application.add_handler(get_leave_conversation_handler())

    # Initialize browser manager when bot starts
    async def post_init(app: Application):
        logger.info("Initializing Playwright browser...")
        await browser_manager.start()

    async def post_shutdown(app: Application):
        logger.info("Shutting down Playwright browser...")
        await browser_manager.stop()

    application.post_init = post_init
    application.post_shutdown = post_shutdown

    logger.info("Bot started. Press Ctrl-C to stop.")
    # Run the bot until the user presses Ctrl-C
    application.run_polling()

if __name__ == "__main__":
    from telegram import Update # imported here to be used in run_polling
    main()
