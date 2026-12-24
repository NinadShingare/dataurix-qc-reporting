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
- `test-data1000rows-with-duplicates-v5.xlsx`: the same again, plus near-duplicates for the
  `similar_key` check (rows 1053 to 1064)
- `test-data-realistic-1000rows.xlsx`: invented data that looks like a real HR extract, with
  duplicates, rehires and errors. `test-data-realistic-answer-key.xlsx` lists every one of them

Tests:

    .venv\Scripts\python -m pytest

The rules, sheets and column names are in `config.yaml`. Restart the app after changing it
(Ctrl+C, then start it again): `--reload` only notices changes in `.py` files, not in `config.yaml`.
The original data has no bank account column, so that rule shows as SKIPPED RUN for it.
The file with duplicates has a bank account column with mock numbers.

The `exact_match` rule compares whole rows, exactly as typed. Columns that differ even between
exact copies, such as a serial number, must be listed under `exact_match_ignore`.

Every rule searches all rows, but each person is counted only once in the report: under
`rehired` if they were, otherwise under the first rule in `config.yaml` that found them. So the
lines of the Summary add up to the Total. The `Matched on` column lists every rule that found a row.

The report shows the rules under plain names, such as "Duplicate: same name and phone" for
`name_phone`. Change them under `rule_labels` in `config.yaml`.

Someone with both an active and an inactive record has left and joined again. They are
reported under `rehired` instead of under the rules. The values that mean inactive are listed
under `inactive_statuses`.

The `similar_key` check looks for possible duplicates among the records that no rule found. It takes
a few characters of each column under `similar_key` in `config.yaml` and joins them into one string
per record. Two records whose strings are at least `min_similarity` percent alike are listed for a
person to review. They are not confirmed duplicates, so they stay in the unique count, and their
Summary line comes after the Total. To stay fast with many records, two records are only compared if
their piece of at least one `compare_if_same` column is the same.

The report has a Summary tab, and for each checked sheet a `Dup - ...` tab (the full rows),
a `Status Inference - ...` tab (one line per person, with the result in words) and a
`Possible - ...` tab (one line per pair with a similar string).

To check several sheets, list each one under `sheets` in `config.yaml` with its own column
names. Each sheet is checked on its own, so duplicates across sheets are not found.

The last rule above (same name, different bank account) is not implemented yet.