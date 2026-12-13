"""Getting your data out (#175): your own rows as CSV files in a ZIP, and the net worth report as a
PDF. Read-only, so nothing is recorded; rate-limited like the imports, as both read everything."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.orm import Session

from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.household import SCOPE_DESCRIPTION, Scope
from app.core.rate_limit import limiter
from app.core.users import User
from app.modules.export.csv_export import export_zip
from app.modules.export.report.figures import report_figures
from app.modules.export.report.pdf import render_report
from app.modules.export.report.text import Lang

router = APIRouter(prefix="/export", tags=["export"])

EXPORT_RATE_LIMIT = "10/minute"
_CHUNK = 64 * 1024


def _headers(file_name: str) -> dict[str, str]:
    return {"Content-Disposition": f'attachment; filename="{file_name}"', "Cache-Control": "no-store"}


@router.get(
    "/data.zip",
    response_class=StreamingResponse,
    responses={200: {"content": {"application/zip": {}}, "description": "One CSV per table, and a README"}},
)
@limiter.limit(EXPORT_RATE_LIMIT)
def export_data(request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    today = datetime.now(UTC).date()
    archive = export_zip(db, user, today)

    def chunks():
        with archive:
            while chunk := archive.read(_CHUNK):
                yield chunk

    return StreamingResponse(chunks(), media_type="application/zip",
                             headers=_headers(f"croesus-export-{today.isoformat()}.zip"))


@router.get(
    "/report.pdf",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}, "description": "The net worth report"}},
)
@limiter.limit(EXPORT_RATE_LIMIT)
def export_report(
    request: Request,
    scope: Scope = Query(Scope.MINE, description=SCOPE_DESCRIPTION + " (household falls back to mine without one)"),
    lang: Lang = Query(Lang.EN, description="The report's language"),
    charts: bool = Query(True, description="With charts, or tables in their place"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    today = datetime.now(UTC).date()
    figures = report_figures(db, user, scope, today)
    kind = "-household" if figures.scope == Scope.HOUSEHOLD else ""
    return Response(render_report(figures, lang, charts), media_type="application/pdf",
                    headers=_headers(f"croesus-net-worth{kind}-{today.isoformat()}.pdf"))
