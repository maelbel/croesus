"""Receiving an import file: a size cap checked before reading it all, a rate limit, and a safe
file name. The file is only ever held in memory for the request, never stored."""

from pathlib import PurePath

from fastapi import HTTPException, Request, UploadFile
from pydantic import BaseModel, ValidationError

MAX_FILE_BYTES = 5 * 1024 * 1024
IMPORT_RATE_LIMIT = "30/minute"
_MULTIPART_OVERHEAD = 64 * 1024
TOO_LARGE = f"The file is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB."


def read_upload(request: Request, file: UploadFile) -> bytes:
    # Refuse an obviously oversized request from its declared length before reading the file.
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_FILE_BYTES + _MULTIPART_OVERHEAD:
        raise HTTPException(status_code=413, detail=TOO_LARGE)
    data = file.file.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail=TOO_LARGE)
    return data


def upload_file_name(file: UploadFile, default: str = "statement") -> str:
    return PurePath(file.filename or default).name[:255]


def layout_from_form[LayoutT: BaseModel](model: type[LayoutT], raw: str | None) -> LayoutT | None:
    """The `csv_layout` form field: a JSON layout, required for CSV files only. A layout that
    doesn't validate is refused with each reason."""
    if not raw:
        return None
    try:
        return model.model_validate_json(raw)
    except ValidationError as exc:
        reasons = "; ".join(error["msg"].removeprefix("Value error, ") for error in exc.errors())
        raise HTTPException(status_code=422, detail=f"Invalid CSV settings: {reasons}") from None
