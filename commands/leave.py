import logging
import re
from datetime import datetime, timedelta
from telegram import (
    Update, 
    InlineKeyboardMarkup,
    InlineKeyboardButton
)
from telegram.ext import (
    ContextTypes,
    ConversationHandler,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    filters,
)
from portal.actions import submit_leave_application, fetch_leave_form_metadata
from commands.handlers import handle_onboarding

logger = logging.getLogger(__name__)

(
    LEAVE_TYPE,
    VISIT_PLACE,
    ADDRESS,
    RELATIVE_MOBILE,
    START_DATE,
    START_TIME,
    END_DATE,
    END_TIME,
    REASON,
    CONFIRMATION,
) = range(10)

def format_preview(data: dict) -> str:
    start = f"{data.get('start_date')} {data.get('start_time')}"
    end = f"{data.get('end_date')} {data.get('end_time')}"
    
    return (
        "📄 *Leave Application Preview*\n\n"
        f"Leave Type: {data.get('leave_type_label')}\n"
        f"Visit Place: {data.get('visit_place')}\n"
        + (f"Address: {data.get('address')}\n" if data.get('address') else "") +
        f"Relative Mobile: {data.get('relative_mobile')}\n"
        f"Start: {start}\n"
        f"End: {end}\n"
        f"Reason: {data.get('reason')}\n\n"
        "Please confirm your submission below:"
    )

async def leave_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Start the leave application conversation."""
    user_id = str(update.effective_user.id)
    logger.info(f"ENTER leave_start for user {user_id}")
    
    try:
        msg = await update.message.reply_text("⏳ Fetching live form options...")
        
        try:
            metadata = await fetch_leave_form_metadata(user_id=user_id)
        except Exception as e:
            if str(e) == "SESSION_EXPIRED":
                success = await handle_onboarding(msg, user_id)
                if success:
                    logger.info(f"Onboarding successful. Automatically retrying leave_start for user {user_id}.")
                    return await leave_start(update, context)
                return ConversationHandler.END
            else:
                logger.error(f"Error in leave_start during metadata fetch for user {user_id}: {e}")
                await msg.edit_text(f"❌ Error fetching form data: {e}")
                return ConversationHandler.END

        leave_types = metadata.get("leave_types", [])
        
        context.user_data["metadata"] = metadata
        
        keyboard = []
        for lt in leave_types:
            idx = leave_types.index(lt)
            keyboard.append([InlineKeyboardButton(lt["label"], callback_data=f"lt_{idx}")])
            
        keyboard.append([InlineKeyboardButton("❌ Cancel", callback_data="cancel")])
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await msg.edit_text("Select Leave Type:", reply_markup=reply_markup)
        logger.info(f"Successfully started leave conversation for user {user_id}")
        return LEAVE_TYPE
        
    except Exception as e:
        logger.error(f"CRITICAL ERROR in leave_start for user {user_id}: {e}", exc_info=True)
        try:
            await update.message.reply_text(f"❌ A critical error occurred: {str(e)}")
        except:
            pass
        return ConversationHandler.END

    leave_types = metadata.get("leave_types", [])
    
    context.user_data["metadata"] = metadata
    
    keyboard = []
    for lt in leave_types:
        # callback_data max 64 bytes. We store index to map to the dict safely
        idx = leave_types.index(lt)
        keyboard.append([InlineKeyboardButton(lt["label"], callback_data=f"lt_{idx}")])
        
    keyboard.append([InlineKeyboardButton("❌ Cancel", callback_data="cancel")])
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await msg.edit_text("Select Leave Type:", reply_markup=reply_markup)
    return LEAVE_TYPE

async def leave_type_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Handle leave type selection."""
    query = update.callback_query
    await query.answer()
    
    if query.data == "cancel":
        await query.edit_message_text("Leave application canceled.")
        context.user_data.clear()
        return ConversationHandler.END
        
    idx = int(query.data.split("_")[1])
    selected = context.user_data["metadata"]["leave_types"][idx]
    
    context.user_data["leave_type_value"] = selected["value"]
    context.user_data["leave_type_label"] = selected["label"]
    
    visit_places = context.user_data["metadata"].get("visit_places", [])
    
    keyboard = []
    for vp in visit_places:
        keyboard.append([InlineKeyboardButton(vp, callback_data=f"vp_{vp}")])
    keyboard.append([InlineKeyboardButton("❌ Cancel", callback_data="cancel")])
    
    await query.edit_message_text(f"Selected: {selected['label']}\n\nSelect Visit Place:", reply_markup=InlineKeyboardMarkup(keyboard))
    return VISIT_PLACE

async def visit_place_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Handle visit place selection."""
    query = update.callback_query
    await query.answer()
    
    if query.data == "cancel":
        await query.edit_message_text("Leave application canceled.")
        context.user_data.clear()
        return ConversationHandler.END
        
    vp = query.data.split("vp_")[1]
    context.user_data["visit_place"] = vp
    
    await query.edit_message_text(f"Selected Visit Place: {vp}")
    
    if vp.lower() == "other":
        await query.message.reply_text("Enter Address:")
        return ADDRESS
    else:
        await query.message.reply_text("Enter Mobile No of Relative (10 digits):")
        return RELATIVE_MOBILE

async def address(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Store address and ask for mobile."""
    context.user_data["address"] = update.message.text
    await update.message.reply_text("Enter Mobile No of Relative (10 digits):")
    return RELATIVE_MOBILE

async def relative_mobile(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Store relative mobile and ask for start date."""
    text = update.message.text
    
    if not re.match(r"^\d{10}$", text):
        await update.message.reply_text("Invalid format. Please enter exactly 10 digits for the Mobile No:")
        return RELATIVE_MOBILE
        
    context.user_data["relative_mobile"] = text
    
    now = datetime.now()
    today = now.strftime("%d %b %Y")
    tomorrow = (now + timedelta(days=1)).strftime("%d %b %Y")
    day_after = (now + timedelta(days=2)).strftime("%d %b %Y")
    
    keyboard = [
        [InlineKeyboardButton(f"Today ({today})", callback_data=f"sd_{today}")],
        [InlineKeyboardButton(f"Tomorrow ({tomorrow})", callback_data=f"sd_{tomorrow}")],
        [InlineKeyboardButton(f"Day After ({day_after})", callback_data=f"sd_{day_after}")],
        [InlineKeyboardButton("❌ Cancel", callback_data="cancel")]
    ]
    
    await update.message.reply_text("Select Leave Start Date (or type Custom Date DD MMM YYYY):", reply_markup=InlineKeyboardMarkup(keyboard))
    return START_DATE

async def date_text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE, is_start: bool) -> int:
    text = update.message.text
    try:
        dt = datetime.strptime(text, "%d %b %Y")
        key = "start_date" if is_start else "end_date"
        context.user_data[key] = text
        
        return await send_time_picker(update, context, is_start)
    except ValueError:
        await update.message.reply_text("Invalid format. Please use DD MMM YYYY (e.g., 12 May 2026):")
        return START_DATE if is_start else END_DATE

async def start_date_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    return await date_text_handler(update, context, True)

async def end_date_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    return await date_text_handler(update, context, False)

async def date_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    
    if query.data == "cancel":
        await query.edit_message_text("Leave application canceled.")
        context.user_data.clear()
        return ConversationHandler.END
        
    is_start = query.data.startswith("sd_")
    date_val = query.data.split("_")[1]
    
    key = "start_date" if is_start else "end_date"
    context.user_data[key] = date_val
    
    await query.edit_message_text(f"Selected Date: {date_val}")
    
    if is_start:
        return await send_time_picker_query(query, context, True)
    else:
        return await send_time_picker_query(query, context, False)

def generate_time_slots():
    slots = []
    for minutes in range(5 * 60, 22 * 60 + 46, 15):
        h = minutes // 60
        m = minutes % 60
        ampm = "AM" if h < 12 else "PM"
        display_h = h if h <= 12 else h - 12
        if display_h == 0:
            display_h = 12
        slots.append(f"{display_h:02d}:{m:02d} {ampm}")
    return slots

def build_time_keyboard(is_start: bool):
    times = generate_time_slots()
    keyboard = []
    prefix = "st_" if is_start else "et_"
    
    # 4 buttons per row for clean UI
    row = []
    for t in times:
        row.append(InlineKeyboardButton(t, callback_data=f"{prefix}{t}"))
        if len(row) == 4:
            keyboard.append(row)
            row = []
    if row:
        keyboard.append(row)
        
    keyboard.append([InlineKeyboardButton("❌ Cancel", callback_data="cancel")])
    return keyboard

async def send_time_picker(update: Update, context: ContextTypes.DEFAULT_TYPE, is_start: bool) -> int:
    keyboard = build_time_keyboard(is_start)
    state_msg = "Start" if is_start else "Ending"
    await update.message.reply_text(f"Select Leave {state_msg} Time (or type custom HH:MM AM/PM):", reply_markup=InlineKeyboardMarkup(keyboard))
    return START_TIME if is_start else END_TIME

async def send_time_picker_query(query, context, is_start: bool) -> int:
    keyboard = build_time_keyboard(is_start)
    state_msg = "Start" if is_start else "Ending"
    await query.message.reply_text(f"Select Leave {state_msg} Time (or type custom HH:MM AM/PM):", reply_markup=InlineKeyboardMarkup(keyboard))
    return START_TIME if is_start else END_TIME

async def time_text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE, is_start: bool) -> int:
    text = update.message.text
    try:
        datetime.strptime(text, "%I:%M %p")
        key = "start_time" if is_start else "end_time"
        context.user_data[key] = text
        
        if is_start:
            return await send_end_date_picker(update, context)
        else:
            return await ask_reason(update, context)
    except ValueError:
        await update.message.reply_text("Invalid format. Please use HH:MM AM/PM (e.g., 06:00 PM):")
        return START_TIME if is_start else END_TIME

async def start_time_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    return await time_text_handler(update, context, True)

async def end_time_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    return await time_text_handler(update, context, False)

async def time_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    
    if query.data == "cancel":
        await query.edit_message_text("Leave application canceled.")
        context.user_data.clear()
        return ConversationHandler.END
        
    is_start = query.data.startswith("st_")
    time_val = query.data.split("_")[1]
    
    key = "start_time" if is_start else "end_time"
    context.user_data[key] = time_val
    
    await query.edit_message_text(f"Selected Time: {time_val}")
    
    if is_start:
        return await send_end_date_picker_query(query, context)
    else:
        # validate datetime
        try:
            start_str = f"{context.user_data['start_date']} {context.user_data['start_time']}"
            end_str = f"{context.user_data['end_date']} {context.user_data['end_time']}"
            start_dt = datetime.strptime(start_str, "%d %b %Y %I:%M %p")
            end_dt = datetime.strptime(end_str, "%d %b %Y %I:%M %p")
            
            if end_dt <= start_dt:
                await query.message.reply_text("Ending time must be AFTER starting time. Let's select End Date again.")
                return await send_end_date_picker_query(query, context)
                
            # Both strings valid and logic matches
            context.user_data["start_datetime"] = start_str
            context.user_data["end_datetime"] = end_str
            
        except Exception as e:
            logger.error(f"Date validation error: {e}")
            await query.message.reply_text("Error processing dates. Please select End Date again.")
            return await send_end_date_picker_query(query, context)

        return await ask_reason_query(query, context)

async def send_end_date_picker(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    now = datetime.now()
    today = now.strftime("%d %b %Y")
    tomorrow = (now + timedelta(days=1)).strftime("%d %b %Y")
    day_after = (now + timedelta(days=2)).strftime("%d %b %Y")
    
    keyboard = [
        [InlineKeyboardButton(f"Today ({today})", callback_data=f"ed_{today}")],
        [InlineKeyboardButton(f"Tomorrow ({tomorrow})", callback_data=f"ed_{tomorrow}")],
        [InlineKeyboardButton(f"Day After ({day_after})", callback_data=f"ed_{day_after}")],
        [InlineKeyboardButton("❌ Cancel", callback_data="cancel")]
    ]
    
    await update.message.reply_text("Select Leave Ending Date:", reply_markup=InlineKeyboardMarkup(keyboard))
    return END_DATE

async def send_end_date_picker_query(query, context) -> int:
    now = datetime.now()
    today = now.strftime("%d %b %Y")
    tomorrow = (now + timedelta(days=1)).strftime("%d %b %Y")
    day_after = (now + timedelta(days=2)).strftime("%d %b %Y")
    
    keyboard = [
        [InlineKeyboardButton(f"Today ({today})", callback_data=f"ed_{today}")],
        [InlineKeyboardButton(f"Tomorrow ({tomorrow})", callback_data=f"ed_{tomorrow}")],
        [InlineKeyboardButton(f"Day After ({day_after})", callback_data=f"ed_{day_after}")],
        [InlineKeyboardButton("❌ Cancel", callback_data="cancel")]
    ]
    
    await query.message.reply_text("Select Leave Ending Date:", reply_markup=InlineKeyboardMarkup(keyboard))
    return END_DATE

async def ask_reason(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text("Enter Reason of Leaving:")
    return REASON

async def ask_reason_query(query, context) -> int:
    await query.message.reply_text("Enter Reason of Leaving:")
    return REASON

async def reason(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Store reason and show preview."""
    context.user_data["reason"] = update.message.text
    
    preview = format_preview(context.user_data)
    
    keyboard = [
        [
            InlineKeyboardButton("✅ Submit Leave", callback_data="submit_leave"),
            InlineKeyboardButton("❌ Cancel", callback_data="cancel_leave")
        ]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(preview, parse_mode='Markdown', reply_markup=reply_markup)
    return CONFIRMATION

async def confirm_leave_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Submit the leave application via inline button."""
    query = update.callback_query
    await query.answer()
    
    if query.data == "cancel_leave" or query.data == "cancel":
        logger.info(f"User {update.effective_user.id} canceled leave submission via button.")
        context.user_data.clear()
        await query.edit_message_text("Leave application canceled.")
        return ConversationHandler.END
        
    logger.info(f"Leave submitted only after explicit Telegram confirmation by user {update.effective_user.id}.")
    
    await query.edit_message_text("⏳ Submitting your leave application, please wait...")
    
    try:
        # Prepare data for portal action
        submit_data = {
            "leave_type": context.user_data.get("leave_type_value"),
            "visit_place": context.user_data.get("visit_place"),
            "address": context.user_data.get("address", ""),
            "relative_mobile": context.user_data.get("relative_mobile", ""),
            "start_datetime": context.user_data.get("start_datetime"),
            "end_datetime": context.user_data.get("end_datetime"),
            "reason": context.user_data.get("reason", "")
        }
        
        user_id = str(update.effective_user.id)
        result = await submit_leave_application(user_id=user_id, data=submit_data)
        await query.edit_message_text(f"✅ Leave Application Submitted Successfully\n\n{result}")
    except Exception as e:
        if str(e) == "SESSION_EXPIRED":
            logger.error("Session expired during leave submission.")
            await handle_onboarding(query.message, user_id)
        else:
            logger.error(f"Error submitting leave: {str(e)}")
            await query.edit_message_text(f"❌ Failed to submit leave.\nError: {str(e)}")
        
    context.user_data.clear()
    return ConversationHandler.END

async def cancel_leave(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Cancel the leave application via command."""
    logger.info(f"User {update.effective_user.id} canceled leave submission.")
    context.user_data.clear()
    
    if update.message:
        await update.message.reply_text("Leave application canceled.")
    elif update.callback_query:
        await update.callback_query.edit_message_text("Leave application canceled.")
        
    return ConversationHandler.END

def get_leave_conversation_handler():
    return ConversationHandler(
        entry_points=[CommandHandler("leave", leave_start)],
        states={
            LEAVE_TYPE: [CallbackQueryHandler(leave_type_callback, pattern="^(lt_|cancel)")],
            VISIT_PLACE: [CallbackQueryHandler(visit_place_callback, pattern="^(vp_|cancel)")],
            ADDRESS: [MessageHandler(filters.TEXT & ~filters.COMMAND, address)],
            RELATIVE_MOBILE: [MessageHandler(filters.TEXT & ~filters.COMMAND, relative_mobile)],
            START_DATE: [
                CallbackQueryHandler(date_callback, pattern="^(sd_|cancel)"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, start_date_text)
            ],
            START_TIME: [
                CallbackQueryHandler(time_callback, pattern="^(st_|cancel)"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, start_time_text)
            ],
            END_DATE: [
                CallbackQueryHandler(date_callback, pattern="^(ed_|cancel)"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, end_date_text)
            ],
            END_TIME: [
                CallbackQueryHandler(time_callback, pattern="^(et_|cancel)"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, end_time_text)
            ],
            REASON: [MessageHandler(filters.TEXT & ~filters.COMMAND, reason)],
            CONFIRMATION: [
                CallbackQueryHandler(confirm_leave_callback, pattern="^(submit_leave|cancel_leave|cancel)$"),
            ],
        },
        fallbacks=[
            CommandHandler("cancelleave", cancel_leave),
            CallbackQueryHandler(cancel_leave, pattern="^cancel$")
        ],
    )
