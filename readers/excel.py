"""Read the data to check."""
import pandas as pd

from checks.registry import SHEETS


def read_data(file) -> dict[str, pd.DataFrame]:
    """Load every sheet listed in config.yaml. Returns sheet name -> its rows."""
    # Given a list of sheets, pandas returns a dictionary with one table per sheet.
    data = pd.read_excel(file, sheet_name=list(SHEETS), dtype=str)
    return {sheet: prepare(df, SHEETS[sheet]) for sheet, df in data.items()}


def prepare(df: pd.DataFrame, columns: dict[str, str]) -> pd.DataFrame:
    """Rename the configured columns to their short names and add the Excel row number."""
    short_names = {header: name for name, header in columns.items()}
    df.columns = [
        # A column that is not configured keeps its header. If that header happens to be
        # one of the short names, mark it so that the two cannot be mixed up.
        short_names.get(header) or (f"{header} (original)" if header in columns else header)
        for header in df.columns
    ]
    df.insert(0, "Excel row", range(2, len(df) + 2))  # row 1 is the header
    return df
