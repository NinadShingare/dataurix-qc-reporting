"""Clean the values before comparing them, so the same value typed differently still matches."""
import pandas as pd

from checks.registry import DATE_COLUMNS, DATE_FORMATS, PHONE_COLUMNS


def clean(column: pd.Series) -> pd.Series:
    """Choose the cleaning function for a column, as set in config.yaml."""
    if column.name in DATE_COLUMNS:
        return clean_date(column)
    if column.name in PHONE_COLUMNS:
        return clean_phone(column)
    return clean_text(column)


def clean_text(column: pd.Series) -> pd.Series:
    """Ignore case, punctuation and extra spaces: '**Divya  RAO**' -> 'divya rao'"""
    text = column.astype("string").str.lower().str.replace(r"\W+", " ", regex=True).str.strip()
    return text.replace("", pd.NA)  # nothing left means the cell is blank


def clean_date(column: pd.Series) -> pd.Series:
    """
    Read each date in the first format that fits. 
    Invalid dates and unlisted formats populated blank.
    """
    column = column.astype("string").str.strip()  # spaces around a date would stop it from fitting
    dates = pd.Series(pd.NaT, index=column.index, dtype="datetime64[us]")
    for date_format in DATE_FORMATS:
        # errors="coerce" gives a blank where the format does not fit;
        # fillna then fills only the dates that are still missing.
        dates = dates.fillna(pd.to_datetime(column, format=date_format, errors="coerce"))
    return dates


def clean_phone(column: pd.Series) -> pd.Series:
    """
    extract last 10 digits using regex
    Keep the last 10 digits: '+91 98000-00001' -> '9800000001'
    """
    digits = column.astype("string").str.replace(r"\D", "", regex=True).str[-10:]
    return digits.replace("", pd.NA)  # no digits means the cell is blank
