duplicate records
- If employee names  + date of birth + address - is the same flag as duplicate employee
- If employee names + phone no - is the same flag as duplicate employee
- If employee names + email id - is the same flag as duplicate employee
- If employee names + bank account - is the same flag as duplicate
- If employee name is same and bank account is different flag as High severity

# Running the checks

Setup (once):

    python -m venv .venv
    .venv\Scripts\python -m pip install -r requirements.txt

Start the app:

    .venv\Scripts\python -m uvicorn main:app --reload

Then open http://127.0.0.1:8000/docs, upload the employee data under POST /qc and
download the report. Every run also saves its report in the `output` folder,
as `qc_report_<input file name>_<date and time>.xlsx`.

All rules run by default, or with `rules=all`. To run only some, select them under `rules` on that page, or
repeat `rules` in the address:

    curl.exe -F "file=@test-data1000rows.xlsx" -o NUL "http://127.0.0.1:8000/qc?rules=name_phone&rules=name_email"

(`-o NUL` skips the download, because the report is already in the `output` folder.)

Test files:

- `test-data1000rows.xlsx`: the original data
- `test-data1000rows-with-duplicates.xlsx`: the same rows plus added duplicates,
  labelled "Planted: ..." in the DQ Test Scenario column
- `test-data1000rows-with-duplicates-v3.xlsx`: the same again, plus more duplicates and
  employees who left and were rehired

Tests:

    .venv\Scripts\python -m pytest

The rules, sheets and column names are in `config.yaml`. Restart the app after changing it.
The original data has no bank account column, so that rule shows as SKIPPED RUN for it.
The file with duplicates has a bank account column with mock numbers.

The `exact_match` rule compares whole rows, exactly as typed. Columns that differ even between
exact copies, such as a serial number, must be listed under `exact_match_ignore`.

Someone with both an active and an inactive record has left and joined again. They are
reported under `rehired` instead of under the rules. The values that mean inactive are listed
under `inactive_statuses`.

The report has a Summary tab, and for each checked sheet a `Dup - ...` tab (the full rows)
and an `Inference - ...` tab (one line per person, with the result in words).

To check several sheets, list each one under `sheets` in `config.yaml` with its own column
names. Each sheet is checked on its own, so duplicates across sheets are not found.

The last rule above (same name, different bank account) is not implemented yet.