"""
AI Timetable Generator — Dynamic Configuration Manager
Handles loading and saving of weekdays (DAYS) and period timings (TIME_SLOTS).
"""
import json
import logging
import os

logger = logging.getLogger(__name__)

# Paths
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")

# Default settings
DEFAULT_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
DEFAULT_TIME_SLOTS = [
    "10:00 - 11:00",
    "11:00 - 12:00",
    "12:00 - 01:00",
    "02:00 - 03:00",
    "03:00 - 04:00",
    "04:00 - 05:00",
    "05:00 - 06:00"
]

# Active values (lists/dicts are modified in-place to preserve references)
DAYS = []
TIME_SLOTS = []
CONFIG_PARAMS = {
    "start_time": "09:00",
    "duration": 60,
    "count": 7,
    "period_break": 5,
    "short_break_after": 2,
    "short_break_duration": 15,
    "short_break_2_after": 0,
    "short_break_2_duration": 0,
    "lunch_after": 4,
    "lunch_duration": 45
}


def load_config():
    """Load configuration from JSON file or create with defaults."""
    global DAYS, TIME_SLOTS, CONFIG_PARAMS
    DAYS.clear()
    TIME_SLOTS.clear()

    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
                loaded_days = data.get("days")
                loaded_slots = data.get("time_slots")
                DAYS.extend(loaded_days if loaded_days else DEFAULT_DAYS)
                TIME_SLOTS.extend(loaded_slots if loaded_slots else DEFAULT_TIME_SLOTS)
                
                # Load additional parameters
                for key in CONFIG_PARAMS:
                    if key in data:
                        CONFIG_PARAMS[key] = data[key]
                return
        except (OSError, json.JSONDecodeError, TypeError) as exc:
            logger.warning("Error reading config (%s). Reverting to defaults.", exc)

    DAYS.extend(DEFAULT_DAYS)
    TIME_SLOTS.extend(DEFAULT_TIME_SLOTS)
    save_config(DAYS, TIME_SLOTS, CONFIG_PARAMS)

def save_config(new_days, new_time_slots, new_params=None):
    """Save configuration to JSON file and update in-place lists."""
    global DAYS, TIME_SLOTS, CONFIG_PARAMS
    
    # Update active elements in-place to preserve memory references
    DAYS.clear()
    DAYS.extend(new_days)
    TIME_SLOTS.clear()
    TIME_SLOTS.extend(new_time_slots)
    
    if new_params:
        CONFIG_PARAMS.update(new_params)

    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump({
                "days": DAYS,
                "time_slots": TIME_SLOTS,
                **CONFIG_PARAMS
            }, f, indent=4)
        return True
    except OSError as exc:
        logger.error("Error saving config: %s", exc)
        return False

# Initialize at import time
load_config()
