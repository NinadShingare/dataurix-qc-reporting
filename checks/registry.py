"""Loads the settings. Change them in the files, not here.

config.yaml: lists and tables, such as the rules and columns.
.env: settings with a single value, such as the output folder.
"""
import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

PROJECT_FOLDER = Path(__file__).parent.parent
config = yaml.safe_load((PROJECT_FOLDER / "config.yaml").read_text(encoding="utf-8"))

# Makes the values in .env available as environment variables. A variable that is already set
# on the computer or server wins over the one in .env.
load_dotenv(PROJECT_FOLDER / ".env")


def from_env(name: str, default):
    """Read one setting, or use the default if it is missing or empty.

    Environment variables are always text, so convert the value to the type of the default.
    """
    value = os.getenv(name)
    if not value:
        return default
    try:
        return type(default)(value)
    except ValueError:
        raise ValueError(f"{name} in .env must be a number like {default}, not '{value}'") from None


# Sheet name -> its columns, as short name -> Excel header.
SHEETS = config["sheets"]

# Everything below uses the short names, so it applies to every sheet.
RULES = config["rules"]  # rule name -> columns that must all match, or "all" for the whole row
EXACT_MATCH_IGNORE = config["exact_match_ignore"]
INACTIVE_STATUSES = config["inactive_statuses"]
POSSIBLE_MATCH = {  # settings for the match probability
    **config["possible_match"],
    "low_from": from_env("MATCH_LOW_FROM", 50),
    "medium_from": from_env("MATCH_MEDIUM_FROM", 70),
    "high_from": from_env("MATCH_HIGH_FROM", 90),
    "name_similarity": from_env("MATCH_NAME_SIMILARITY", 0.75),
    "expected_duplicates": from_env("MATCH_EXPECTED_DUPLICATES", 0.05),
    "common_value_limit": from_env("MATCH_COMMON_VALUE_LIMIT", 100),
    "sample_pairs": from_env("MATCH_SAMPLE_PAIRS", 200_000),
}
DATE_COLUMNS = config["date_columns"]
PHONE_COLUMNS = config["phone_columns"]
DATE_FORMATS = config["date_formats"]
REPORT_COLUMNS = config["report_columns"]
# A full path in .env, such as D:\reports, replaces the project folder.
OUTPUT_FOLDER = PROJECT_FOLDER / from_env("OUTPUT_FOLDER", "output")
