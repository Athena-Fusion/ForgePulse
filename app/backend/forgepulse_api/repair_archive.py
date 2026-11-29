"""Read-only, source-scoped search of the current repair conclusions."""
from typing import Literal

from fastapi import APIRouter, Depends, Query

from .pilot import reader
from .security import Principal
from .services import pilot_store
from .services.case_loader import CaseValidationError, list_available_cases, load_case_manifest

router = APIRouter(prefix="/pilot")


@router.get("/repairs")
def list_repairs(
    source: Literal["pilot", "demo"],
    status: Literal["confirmed", "unresolved", ""] = "",
    q: str = Query(default="", max_length=120),
    line: str = Query(default="", max_length=180),
    station: str = Query(default="", max_length=180),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=50),
    _: Principal = Depends(reader),
):
    titles = {}
    if source == "demo":
        for case_id in list_available_cases():
            try:
                manifest = load_case_manifest(case_id)
                titles[case_id] = manifest.get("title_zh") or manifest.get("title") or case_id
            except (CaseValidationError, OSError, ValueError):
                titles[case_id] = case_id
    return pilot_store.search_repairs(source=source, query=q.strip(), status=status, line=line,
                                      station=station, offset=offset, limit=limit, sample_titles=titles)
