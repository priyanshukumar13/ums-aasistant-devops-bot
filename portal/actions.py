import logging
import os
import datetime
import re
from zoneinfo import ZoneInfo
from .browser import browser_manager

logger = logging.getLogger(__name__)

TIMETABLE_URL = "https://ums.lpu.in/lpuums/Reports/frmStudentTimeTable.aspx"

def parse_class_cell(cell_text):
    if not cell_text:
        return None
    
    ignore_texts = ["project work", "other weekly activities", "makeup class", "assignment"]
    cell_lower = cell_text.lower()
    for ignore in ignore_texts:
        if ignore in cell_lower:
            return None
            
    # Try to extract "C:CSE357" and "R:36-507"
    # Example: "Lecture / G:All C:CSES009 / R: 34-502 / S:9P149"
    subject_match = re.search(r'C:\s*([A-Za-z0-9]+)', cell_text)
    room_match = re.search(r'R:\s*([A-Za-z0-9\-]+)', cell_text)
    
    class_type = ""
    emoji = ""
    
    if "Lecture" in cell_text or "Lec" in cell_text:
        emoji = "📘"
    elif "Practical" in cell_text or "Prac" in cell_text:
        emoji = "🧪"
    elif "Tutorial" in cell_text or "Tut" in cell_text:
        emoji = "📝"
        
    if subject_match and room_match:
        subject = subject_match.group(1)
        room = room_match.group(1)
        type_str = f" {emoji}" if emoji else ""
        return f"{subject}{type_str} | Room {room}"
    
    # Fallback cleanup
    cleaned = cell_text.replace("\n", " ").strip()
    return cleaned if cleaned else None

def normalize_time(time_text):
    time_text = time_text.strip().upper()
    
    parts = [p.strip() for p in time_text.split("-")]
    if len(parts) != 2:
        return time_text.replace(" ", "")
        
    def parse_part(p):
        is_pm = "PM" in p
        is_am = "AM" in p
        
        p = p.replace("AM", "").replace("PM", "").strip()
        
        if ":" in p:
            h, m = map(int, p.split(":"))
        else:
            h = int(p)
            m = 0
            
        if is_pm and h < 12:
            h += 12
        elif is_am and h == 12:
            h = 0
        elif not is_am and not is_pm:
            # Heuristic: college hours 8 to 20
            if h < 8:
                h += 12
                
        return f"{h:02d}:{m:02d}"

    try:
        start_t = parse_part(parts[0])
        end_t = parse_part(parts[1])
        return f"{start_t}-{end_t}"
    except:
        return time_text.replace(" ", "")

def get_class_time_range(time_range_str):
    parts = time_range_str.split("-")
    try:
        h1, m1 = map(int, parts[0].split(":"))
        h2, m2 = map(int, parts[1].split(":"))
        return h1 * 60 + m1, h2 * 60 + m2
    except:
        return 9999, 9999

def format_timetable_response(schedule, mode, current_day_name, current_minutes):
    """
    Common formatting logic for both modern and legacy parsers.
    """
    # Sort classes chronologically
    for day in schedule:
        schedule[day].sort(key=lambda x: x["start"])
    
    if mode == "next":
        today_classes = schedule.get(current_day_name, [])
        upcoming = [c for c in today_classes if c["start"] > current_minutes]
        
        if not upcoming:
            return "Free for the rest of the day! 🎉"
        
        next_c = upcoming[0]
        res = f"⏭ **Next Class**\n{next_c['time']} → {next_c['class']}"
        return res
    
    elif mode == "today":
        today_classes = schedule.get(current_day_name, [])
        if not today_classes:
            return f"No classes scheduled for today ({current_day_name})! 🎉"
            
        reply = f"📅 **{current_day_name}**\n"
        for c in today_classes:
            prefix = "👉 " if c["start"] <= current_minutes <= c["end"] else ""
            reply += f"{prefix}{c['time']} → {c['class']}\n"
        return reply.strip()
        
    else:
        reply = ""
        for day, classes in schedule.items():
            if not classes:
                continue
            reply += f"📅 **{day}**\n"
            for c in classes:
                reply += f"{c['time']} → {c['class']}\n"
            reply += "\n"
        
        if not reply:
            return "No classes found in timetable."
        else:
            return reply.strip()

async def get_timetable(user_id: str, mode="all") -> str:
    """
    Navigates to the timetable page and extracts the current schedule.
    mode options: 'all', 'today', 'next'
    """
    page = await browser_manager.new_page(user_id)
    
    try:
        logger.info(f"Opening timetable page: {TIMETABLE_URL}")
        
        try:
            await page.goto(TIMETABLE_URL, timeout=60000, wait_until="domcontentloaded")
        except Exception as e:
            logger.warning(f"First goto failed: {e}. Retrying after 2 seconds...")
            await page.wait_for_timeout(2000)
            await page.goto(TIMETABLE_URL, timeout=60000, wait_until="domcontentloaded")
        
        current_url = page.url
        page_title = await page.title()
        logger.info(f"Current URL: {current_url} | Page Title: {page_title}")
        
        if "login" in current_url.lower() or "signin" in current_url.lower() or "turnstile" in current_url.lower():
            logger.error("SESSION EXPIRED: Redirected to login page.")
            raise Exception("SESSION_EXPIRED")

        # Use Asia/Kolkata timezone with fallback for Windows lacking tzdata
        try:
            tz = ZoneInfo("Asia/Kolkata")
        except Exception:
            tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
            
        now = datetime.datetime.now(tz)
        current_day_name = now.strftime("%A")
        current_minutes = now.hour * 60 + now.minute
        
        logger.info("Attempting to parse modern DIV-based timetable...")
        
        # Save debug HTML for inspection
        try:
            content = await page.content()
            with open("timetable_debug.html", "w", encoding="utf-8") as f:
                f.write(content)
            logger.info("Saved page content to timetable_debug.html")
        except Exception as e:
            logger.warning(f"Failed to save debug HTML: {e}")

        # Wait for modern UI markers
        modern_ui_found = False
        try:
            # Look for common modern UI markers
            await page.wait_for_selector(".card-container, .w-schedule, .weekly-schedule, .schedule-card", timeout=5000)
            modern_ui_found = True
            logger.info("Modern timetable UI detected via selectors.")
        except:
            # Fallback to checking page text
            text_content = await page.content()
            if "My Time Table" in text_content or "weekly-schedule.css" in text_content:
                modern_ui_found = True
                logger.info("Modern timetable UI detected via page content.")

        if modern_ui_found:
            try:
                # Modern Parser Logic
                logger.info("Executing modern parser logic...")
                
                # We expect cards or divs for each class. 
                # Common structure: .schedule-card or .event-block
                # Let's try to find all elements that look like a class entry
                events = await page.query_selector_all(".card-container > div, .w-schedule div.event, .weekly-schedule-event, .schedule-card")
                logger.info(f"Found {len(events)} potential schedule event elements.")
                
                if len(events) > 0:
                    schedule = {day: [] for day in ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]}
                    
                    for event in events:
                        # Extract text content from the event card
                        event_text = await event.inner_text()
                        event_text = event_text.replace("\n", " ").strip()
                        
                        # We need to detect Day, Time, and Subject/Room
                        # Heuristic: 
                        # - Days: Monday...Sunday
                        # - Time: HH:MM AM/PM - HH:MM AM/PM
                        
                        found_day = None
                        for day in schedule.keys():
                            if day in event_text:
                                found_day = day
                                break
                        
                        if not found_day:
                            # If no day in card, maybe it's grouped by parent. 
                            # For now, let's assume it's in the card or we skip.
                            continue
                            
                        # Extract time
                        time_match = re.search(r'(\d{1,2}:\d{2}\s*(?:AM|PM))\s*-\s*(\d{1,2}:\d{2}\s*(?:AM|PM))', event_text, re.IGNORECASE)
                        if not time_match:
                            # Try 24h format
                            time_match = re.search(r'(\d{2}:\d{2})\s*-\s*(\d{2}:\d{2})', event_text)
                            
                        if time_match:
                            time_slot = f"{time_match.group(1)}-{time_match.group(2)}"
                            normalized_time = normalize_time(time_slot)
                            start_min, end_min = get_class_time_range(normalized_time)
                            
                            # Extract class info - everything that isn't the day or time
                            class_info = event_text.replace(found_day, "").replace(time_match.group(0), "").strip()
                            # Clean up common debris
                            class_info = re.sub(r'\s+', ' ', class_info)
                            
                            parsed_class = parse_class_cell(class_info)
                            if parsed_class:
                                schedule[found_day].append({
                                    "time": normalized_time,
                                    "class": parsed_class,
                                    "start": start_min,
                                    "end": end_min
                                })
                                logger.info(f"Parsed modern event: {found_day} {normalized_time} -> {parsed_class}")

                    # After parsing all, check if we got anything
                    has_data = any(len(classes) > 0 for classes in schedule.values())
                    if has_data:
                        logger.info("Successfully parsed modern timetable.")
                        res = format_timetable_response(schedule, mode, current_day_name, current_minutes)
                        logger.info(f"Final response (modern/{mode}): {len(res)} chars")
                        return res
                
                logger.warning("Modern UI detected but no events could be parsed. Falling back to old parser...")
            except Exception as e:
                logger.error(f"Error during modern parsing: {e}")
                logger.info("Falling back to old parser...")

        logger.info("Attempting to parse ASP.NET ReportViewer content...")
        
        try:
            # 1. Wait longer for the report to fully render
            await page.wait_for_timeout(5000)
            
            # 2. Try to locate the correct table by finding the "Monday" text and looking up its ancestor table
            logger.info("Searching for timetable table via 'Monday' text ancestor...")
            
            timetable_table = None
            found_frame = None
            
            # Search in all frames
            all_frames = page.frames
            for frame in all_frames:
                try:
                    # Look for Monday and find its closest table ancestor
                    monday_locator = frame.locator("text=Monday").first
                    if await monday_locator.count() > 0:
                        # Find the first table ancestor
                        table_ancestor = frame.locator("text=Monday").locator("xpath=ancestor::table[1]").first
                        if await table_ancestor.count() > 0:
                            # Verify if it also has Tuesday
                            text = await table_ancestor.inner_text()
                            if "Tuesday" in text:
                                timetable_table = table_ancestor
                                found_frame = frame
                                logger.info(f"Successfully located timetable table via ancestor lookup in frame: {frame.url}")
                                break
                except Exception as e:
                    logger.debug(f"Ancestor search failed in frame {frame.url}: {e}")
            
            # 3. Fallback: Search all tables in ReportViewer containers
            if not timetable_table:
                logger.info("Ancestor lookup failed. Searching inside ReportViewer containers...")
                for frame in all_frames:
                    try:
                        # Common ASP.NET ReportViewer container ID pattern
                        containers = await frame.locator("[id*='VisibleReportContent']").all()
                        for container in containers:
                            tables = await container.locator("table").all()
                            logger.info(f"Found {len(tables)} tables inside ReportViewer container.")
                            
                            for i, table in enumerate(tables):
                                text = await table.inner_text()
                                row_count = await table.locator("tr").count()
                                preview = text[:200].replace("\n", " ")
                                logger.info(f"TABLE {i}: rows={row_count} | Preview: {preview}")
                                
                                if "Monday" in text and "Tuesday" in text and row_count > 5:
                                    timetable_table = table
                                    found_frame = frame
                                    logger.info(f"Found timetable table via container search (TABLE {i}).")
                                    break
                            if timetable_table: break
                    except Exception as e:
                        continue
                    if timetable_table: break

            if timetable_table and found_frame:
                # Extract all row data from THIS specific table
                rows_data = await timetable_table.evaluate("""(table) => {
                    const rows = Array.from(table.querySelectorAll(':scope > tbody > tr, :scope > tr'));
                    return rows.map(r => {
                        const cells = Array.from(r.querySelectorAll(':scope > td, :scope > th'));
                        return cells.map(c => c.innerText.replace(/\\n+/g, ' ').trim());
                    });
                }""")
                
                logger.info(f"Extracted {len(rows_data)} rows from the identified timetable table.")
                
                if len(rows_data) < 2:
                    raise ValueError("Table found but has too few rows.")
                
                weekdays = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
                header_mapping = {}
                time_col_idx = 0
                
                for r_idx, row in enumerate(rows_data):
                    found_header = False
                    for c_idx, cell in enumerate(row):
                        if cell.capitalize() in weekdays:
                            header_mapping[c_idx] = cell.capitalize()
                            found_header = True
                    if found_header:
                        logger.info(f"Detected weekday headers at row {r_idx}: {header_mapping}")
                        if min(header_mapping.keys()) > 0:
                            time_col_idx = min(header_mapping.keys()) - 1
                        break
                
                if not header_mapping:
                    raise ValueError("Could not find weekday headers in any table row.")
                
                schedule = {day: [] for day in header_mapping.values()}
                
                for row in rows_data:
                    if len(row) <= time_col_idx:
                        continue
                        
                    time_slot = row[time_col_idx]
                    if not time_slot:
                        continue
                        
                    if ":" in time_slot or "-" in time_slot:
                        if "AM" in time_slot.upper() or "PM" in time_slot.upper() or (len(time_slot) < 20 and "-" in time_slot):
                            normalized_time = normalize_time(time_slot)
                            start_min, end_min = get_class_time_range(normalized_time)
                            
                            for c_idx, day in header_mapping.items():
                                if c_idx < len(row):
                                    cell_text = row[c_idx]
                                    parsed_class = parse_class_cell(cell_text)
                                    if parsed_class:
                                        schedule[day].append({
                                            "time": normalized_time,
                                            "class": parsed_class,
                                            "start": start_min,
                                            "end": end_min
                                        })

                if schedule:
                    res = format_timetable_response(schedule, mode, current_day_name, current_minutes)
                    logger.info(f"Final response (fallback/{mode}): {len(res)} chars")
                    return res
            else:
                logger.warning("Timetable table not found in any frame.")
                return "Failed to find the timetable grid on the page. Please ensure you are logged in correctly."
                
        except Exception as e:
            logger.error(f"ASP.NET table parsing failed: {e}")
            return "Failed to find or parse timetable. It may have changed layout."

    except Exception as e:
        if str(e) == "SESSION_EXPIRED":
            raise e
        logger.error(f"Error during timetable extraction: {e}")
        return f"An error occurred while fetching the timetable: {str(e)}"
    finally:
        await page.close()

LEAVE_URL = "https://ums.lpu.in/lpuums/frmStudentHostelLeaveApplicationTermWise.aspx"

async def submit_leave_application(user_id: str, data: dict) -> str:
    """
    Submits a leave application using Playwright.
    """
    page = await browser_manager.new_page(user_id)
    
    try:
        logger.info(f"Opening leave page: {LEAVE_URL}")
        try:
            await page.goto(LEAVE_URL, timeout=60000, wait_until="domcontentloaded")
        except Exception as e:
            logger.warning(f"First goto failed: {e}. Retrying after 2 seconds...")
            await page.wait_for_timeout(2000)
            await page.goto(LEAVE_URL, timeout=60000, wait_until="domcontentloaded")
        
        current_url = page.url
        logger.info(f"Current URL after navigating to leave page (submit): {current_url}")
        if "login" in current_url.lower() or "signin" in current_url.lower() or "turnstile" in current_url.lower():
            logger.error("SESSION EXPIRED: Redirected to login page.")
            raise Exception("SESSION_EXPIRED")

        await page.wait_for_selector("select", timeout=30000)

        # Get Leave Type value directly from the dynamic metadata passed by conversation handler
        leave_value = data.get("leave_type", "3") # default to Day Leave (3)
        
        # Select Term
        term_dropdown = page.get_by_label("Term", exact=False)
        if await term_dropdown.count() == 0:
            term_dropdown = page.locator("tr").filter(has_text="Term").locator("select").first
            if await term_dropdown.count() == 0:
                term_dropdown = page.locator("select[name*='LeaveTerm']").first
        
        await term_dropdown.select_option(label="Term-II (January-May)")
        await page.wait_for_timeout(1000)

        # Select Leave Type by value
        leave_dropdown = page.get_by_label("Leave Type", exact=False)
        if await leave_dropdown.count() == 0:
            leave_dropdown = page.locator("tr").filter(has_text="Leave Type").locator("select").first
            if await leave_dropdown.count() == 0:
                leave_dropdown = page.locator("select[name*='LeaveType']").first

        await leave_dropdown.select_option(value=leave_value)
        await page.wait_for_timeout(1500)
        
        # Try finding Visit place dropdown dynamically
        try:
            visit_dropdown = page.locator("select[id*='Visit'], select[name*='Visit']").first
            await visit_dropdown.select_option(label=data.get("visit_place"))
            logger.info(f"Selected visit place: {data.get('visit_place')}. Waiting for ASP.NET AutoPostBack...")
            
            await page.wait_for_timeout(3000)
            try:
                await page.wait_for_load_state("domcontentloaded", timeout=5000)
            except:
                pass
                
            logger.info(f"Postback wait complete. URL: {page.url}")
            logger.info(f"Total Textareas: {await page.locator('textarea').count()}")
            logger.info(f"Total Inputs: {await page.locator('input').count()}")
            
        except Exception as e:
            logger.warning(f"Could not interact with Visit place dropdown: {e}")

        # If Other, address textarea
        if data.get("visit_place", "").lower() == "other":
            try:
                address_input = page.locator("#ctl00_cphHeading_txtPlaceToVisit")
                await address_input.wait_for(state="attached", timeout=10000)
                await address_input.fill(data.get("address", ""))
            except Exception as e:
                logger.warning(f"Could not find Address input: {e}")

        # Relative Mobile
        try:
            relative_input = page.locator("#ctl00_cphHeading_txtVisitingMobile")
            await relative_input.wait_for(state="attached", timeout=10000)
            await relative_input.fill(data.get("relative_mobile", ""))
        except Exception as e:
            logger.warning(f"Could not find Relative Mobile input: {e}")

        # Fill start datetime
        start_dt = data.get("start_datetime")
        start_input = page.locator("#ctl00_cphHeading_startdateRadDateTimePicker1_dateInput")
        await start_input.evaluate(
            "(el, value) => { el.removeAttribute('readonly'); el.value = value; el.dispatchEvent(new Event('change', { bubbles: true })); el.dispatchEvent(new Event('input', { bubbles: true })); }",
            start_dt
        )
        await start_input.press("Tab")
        await page.wait_for_timeout(500)

        # Fill end datetime
        end_dt = data.get("end_datetime")
        end_input = page.locator("#ctl00_cphHeading_enddateRadDateTimePicker2_dateInput")
        await end_input.evaluate(
            "(el, value) => { el.removeAttribute('readonly'); el.value = value; el.dispatchEvent(new Event('change', { bubbles: true })); el.dispatchEvent(new Event('input', { bubbles: true })); }",
            end_dt
        )
        await end_input.press("Tab")
        await page.wait_for_timeout(500)

        # Reason
        await page.locator("#ctl00_cphHeading_txtLeaveReason").fill(data.get("reason", ""))

        logger.info("Form filled successfully. Clicking submit...")
        
        await page.locator("#ctl00_cphHeading_btnSubmit").click()
        
        await page.wait_for_timeout(3000)
        
        return "Leave application submitted successfully."

    except Exception as e:
        logger.error(f"Error submitting leave application: {e}")
        raise e
    finally:
        await page.close()

# User-scoped cache for dynamic leave form metadata
# Structure: { user_id: { "leave_types": [...], "visit_places": [...] } }
USER_LEAVE_METADATA = {}

async def fetch_leave_form_metadata(user_id: str) -> dict:
    """
    Fetches the dynamic dropdown options from the Leave Portal.
    Uses caching to prevent unnecessary Playwright overhead on subsequent calls.
    """
    if user_id in USER_LEAVE_METADATA and USER_LEAVE_METADATA[user_id].get("leave_types"):
        logger.info(f"Using cached leave form metadata for user {user_id}")
        return USER_LEAVE_METADATA[user_id]

    logger.info(f"Fetching live leave form metadata via Playwright for user {user_id}...")
    page = await browser_manager.new_page(user_id)
    
    try:
        try:
            await page.goto(LEAVE_URL, timeout=60000, wait_until="domcontentloaded")
        except Exception as e:
            logger.warning(f"First goto failed: {e}. Retrying after 2 seconds...")
            await page.wait_for_timeout(2000)
            await page.goto(LEAVE_URL, timeout=60000, wait_until="domcontentloaded")
            
        current_url = page.url
        logger.info(f"Current URL after navigating to leave page (fetch metadata): {current_url}")
        if "login" in current_url.lower() or "signin" in current_url.lower() or "turnstile" in current_url.lower():
            logger.error("SESSION EXPIRED: Redirected to login page.")
            raise Exception("SESSION_EXPIRED")
            
        await page.wait_for_selector("select", timeout=30000)
        
        # 1. Fetch Leave Types
        # Try getting by label first, fallback to text-based locator
        leave_dropdown = page.get_by_label("Leave Type", exact=False)
        if await leave_dropdown.count() == 0:
            leave_dropdown = page.locator("tr").filter(has_text="Leave Type").locator("select").first
            if await leave_dropdown.count() == 0:
                # Last resort based on common ASP.NET name attribute
                leave_dropdown = page.locator("select[name*='LeaveType']").first
        
        await leave_dropdown.wait_for(state="attached", timeout=10000)
        
        options = await leave_dropdown.locator("option").all()
        leave_types = []
        for opt in options:
            label = await opt.text_content()
            value = await opt.get_attribute("value")
            label = label.strip()
            # Ignore placeholder 'Select'
            if label and label.lower() != "select" and value != "0":
                leave_types.append({"label": label, "value": value})
        
        if not leave_types:
            raise ValueError("No leave types found. Selectors may have changed.")
            
        if user_id not in USER_LEAVE_METADATA:
            USER_LEAVE_METADATA[user_id] = {}
        USER_LEAVE_METADATA[user_id]["leave_types"] = leave_types
        logger.info(f"Fetched Leave Types for user {user_id}: {leave_types}")
        
        # 2. Fetch Visit Place
        # We may need to select a leave type first to trigger AutoPostBack for Visit Place.
        first_val = leave_types[0]["value"]
        await leave_dropdown.select_option(value=first_val)
        await page.wait_for_timeout(2000) # Wait for potential AutoPostBack
        
        visit_places = []
        try:
            visit_place_select = page.locator("select[id*='Visit'], select[name*='Visit']").first
            if await visit_place_select.count() > 0:
                vp_options = await visit_place_select.locator("option").all()
                for opt in vp_options:
                    vp_label = await opt.text_content()
                    vp_label = vp_label.strip()
                    if vp_label and vp_label.lower() != "select" and vp_label.lower() != "select visit place":
                        visit_places.append(vp_label)
        except Exception as e:
            logger.warning(f"Failed to fetch dynamic Visit Places: {e}")
            
        if not visit_places:
            # Fallback based on typical options if dynamic fetch fails
            logger.info("Using fallback Visit Places.")
            visit_places = ["Home", "Relative's Home", "Other"]
            
        USER_LEAVE_METADATA[user_id]["visit_places"] = visit_places
        logger.info(f"Fetched Visit Places for user {user_id}: {visit_places}")
        
        return USER_LEAVE_METADATA[user_id]
        
    except Exception as e:
        if str(e) == "SESSION_EXPIRED":
            raise e
            
        logger.error(f"Error fetching leave metadata: {e}")
        # Return fallback metadata if absolutely necessary
        if user_id not in USER_LEAVE_METADATA or not USER_LEAVE_METADATA[user_id].get("leave_types"):
            USER_LEAVE_METADATA[user_id] = {
                "leave_types": [
                    {"label": "Night Leave", "value": "1"},
                    {"label": "Day Leave", "value": "3"},
                    {"label": "Day Leave(Extended Leave Timing)", "value": "6"},
                    {"label": "Night Leave(Extended Leave Timing)", "value": "7"},
                    {"label": "Vacation Leave", "value": "10"}
                ],
                "visit_places": ["Home", "Relative's Home", "Other"]
            }
        return USER_LEAVE_METADATA[user_id]
    finally:
        await page.close()
