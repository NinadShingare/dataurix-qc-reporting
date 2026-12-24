"""Loads the settings from config.yaml, once, when the app starts. Change them there, not here."""
from pathlib import Path

import yaml

CONFIG_FILE = Path(__file__).parent.parent / "config.yaml"
config = yaml.safe_load(CONFIG_FILE.read_text(encoding="utf-8"))

# Sheet name -> its columns, as short name -> Excel header.
SHEETS = config["sheets"]

# Everything below uses the short names, so it applies to every sheet.
RULES = config["rules"]  # rule name -> columns that must all match, or "all" for the whole row
SIMILAR_KEY = config["similar_key"]  # settings for finding possible duplicates
RULE_LABELS = config["rule_labels"]  # rule name -> how it is named in the report
EXACT_MATCH_IGNORE = config["exact_match_ignore"]
INACTIVE_STATUSES = config["inactive_statuses"]
DATE_COLUMNS = config["date_columns"]
PHONE_COLUMNS = config["phone_columns"]
DATE_FORMATS = config["date_formats"]
REPORT_COLUMNS = config["report_columns"]
OUTPUT_FOLDER = CONFIG_FILE.parent / config["output_folder"]
