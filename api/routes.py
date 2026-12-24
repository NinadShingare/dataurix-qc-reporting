"""API layer: receives the file, calls the service, returns the report."""
from enum import Enum
from typing import Annotated
from zipfile import BadZipFile

from fastapi import APIRouter, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse

from checks.registry import RULES
from services.qc_service import run_quality_checks

router = APIRouter()

# "all" and the rule names from config.yaml as a fixed set of choices. FastAPI shows them
# as a list on the /docs page and rejects any other name with error 422.
RuleName = Enum("RuleName", {rule: rule for rule in ["all", *RULES, "similar_key"]}, type=str)



"""Upload the employee data (.xlsx) and get the QC report back.
    duplicate records
    - If employee names  + date of birth + address - is the same flag as duplicate employee
    - If employee names + phone no - is the same flag as duplicate employee
    - If employee names + email id - is the same flag as duplicate employee
    - If employee names + bank account - is the same flag as duplicate
    - If employee name is same and bank account is different flag as High severity
"""
@router.post("/qc")
def run_qc(
    file: UploadFile,
    rules: Annotated[
        list[RuleName] | None,
        Query(description="Rules to run. Choose 'all' or leave empty to run every rule."),
    ] = None,
) -> FileResponse:
    chosen = [rule.value for rule in rules or []]
    if "all" in chosen:
        chosen = []  # an empty list means every rule, also if other rules were chosen as well

    try:
        report = run_quality_checks(file.file, file.filename or "", chosen)
    except (ValueError, BadZipFile) as error:  # not an .xlsx file, or the sheet is missing
        raise HTTPException(400, f"Cannot read the workbook: {error}")
    # Send the saved file. It downloads under the same name as in the output folder.
    return FileResponse(
        report,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=report.name,
    )
