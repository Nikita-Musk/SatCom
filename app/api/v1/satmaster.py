from fastapi import APIRouter, HTTPException

from app.application.satmaster_report import ReportError, compare, parse_report
from app.schemas.satmaster import ComparisonRowDto, SatmasterCompareRequest, SatmasterCompareResponse

router = APIRouter(tags=["satmaster"])

HEADER_KEYS = ("Service Name", "Coverage", "Uplink earth station", "Downlink earth station", "Satellite name", "Modcod")


@router.post("/satmaster/compare", response_model=SatmasterCompareResponse)
def post_compare(request: SatmasterCompareRequest) -> SatmasterCompareResponse:
    """
    Recalculate a SatMaster Pro report (its HTML page) with our budget and compare it with the program row by row.
    """
    try:
        report = parse_report(request.html)
        comparison = compare(report, request.weather, request.rainfall_map)
    except (ReportError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    assert comparison.response is not None and comparison.request is not None
    rows = [
        ComparisonRowDto(
            section=row.section,
            label=row.label,
            column=row.column,
            reported=row.reported,
            ours=None if row.ours is None else round(row.ours, 4),
            difference=None if row.difference is None else round(row.difference, 4),
            tolerance=row.tolerance,
            ok=row.ok,
            known=row.known,
        )
        for row in comparison.rows
    ]
    return SatmasterCompareResponse(
        weather=comparison.weather,
        title={key: report.header[key] for key in HEADER_KEYS if key in report.header},
        rows=rows,
        mismatches=len(comparison.mismatches),
        known_differences=len(comparison.known_differences),
        notes=comparison.notes,
        request=comparison.request,
        budget=comparison.response,
    )
