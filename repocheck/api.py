import asyncio
from datetime import UTC, datetime
from pathlib import Path
from threading import BoundedSemaphore

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .advice import AISettings, AdviceError, AdviceRequest, AdviceResponse, AdviceSnapshots, advice_snapshot, generate_advice
from .config import DEFAULT_LIMITS
from .models import Notice, ScanRequest, ScanResult
from .risks import RiskSummary, summarize_risks
from .scanner import SCAN_RULE_VERSION, scan_repository
from .scoring import ReadinessScore, score_scan


class ScanReport(ScanResult):
    scan_rule_version: str = SCAN_RULE_VERSION
    score: ReadinessScore | None = None
    risk_summary: RiskSummary | None = None
    report_id: str | None = None


router = APIRouter()
scan_slots = BoundedSemaphore(DEFAULT_LIMITS.concurrent_scans)
advice_slots = asyncio.Semaphore(2)
snapshots = AdviceSnapshots()


def failure(code: str, message: str) -> ScanReport:
    now = datetime.now(UTC)
    return ScanReport(status="failed", started_at=now, finished_at=now, error=Notice(code=code, message=message))


def advice_failure(code: str, message: str) -> AdviceResponse:
    return AdviceResponse(status="unavailable", error=Notice(code=code, message=message))


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.post(
    "/api/v1/scans", response_model=ScanReport,
    responses={
        413: {"model": ScanReport, "description": "Repository resource limit"},
        422: {"model": ScanReport, "description": "Invalid JSON or GitHub repository URL"},
        429: {"model": ScanReport, "description": "No scan slot available"},
        502: {"model": ScanReport, "description": "Repository acquisition or read failure"},
        503: {"model": ScanReport, "description": "Git CLI unavailable"},
        504: {"model": ScanReport, "description": "Timeout before useful coverage"},
    },
)
def scan(request: ScanRequest, response: Response) -> ScanReport:
    if not scan_slots.acquire(blocking=False):
        response.status_code = 429
        response.headers["Retry-After"] = "5"
        return failure("scan_slots_busy", "Scan capacity is busy. Retry later.")
    try:
        result, response.status_code = scan_repository(request.url)
        score = score_scan(result)
        risks = summarize_risks(result)
        identifier = snapshots.save(advice_snapshot(result, score, risks)) if score and risks else None
        return ScanReport(**result.model_dump(), score=score, risk_summary=risks, report_id=identifier)
    finally:
        scan_slots.release()


@router.post(
    "/api/v1/advice", response_model=AdviceResponse,
    responses={status: {"model": AdviceResponse} for status in (404, 422, 429, 502, 503, 504)},
)
async def advice(request: AdviceRequest, response: Response) -> AdviceResponse:
    try:
        settings = AISettings.from_environment()
    except AdviceError as error:
        response.status_code = error.status
        return advice_failure(error.code, str(error))
    if settings is None:
        response.status_code = 503
        return advice_failure("ai_unconfigured", "AI advice is disabled or missing valid server configuration.")
    snapshot = snapshots.get(request.report_id)
    if snapshot is None:
        response.status_code = 404
        return advice_failure("report_expired", "The advice snapshot is unavailable. Scan the repository again.")
    if advice_slots.locked():
        response.status_code = 429
        response.headers["Retry-After"] = "5"
        return advice_failure("ai_busy", "AI capacity is busy. Retry later.")
    async with advice_slots:
        try:
            content = await generate_advice(settings, snapshot)
            return AdviceResponse(status="generated", advice=content)
        except AdviceError as error:
            response.status_code = error.status
            return advice_failure(error.code, str(error))


app = FastAPI(title="RepoCheck", version="0.3.0")
app.include_router(router)


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, _error: RequestValidationError) -> JSONResponse:
    if request.url.path == "/api/v1/advice":
        result = advice_failure("invalid_advice_request", "Send the report_id returned by the scan endpoint.")
        return JSONResponse(result.model_dump(mode="json"), status_code=422)
    report = failure("invalid_request", "Send a JSON object containing a non-empty URL up to 256 characters.")
    return JSONResponse(report.model_dump(mode="json"), status_code=422)


frontend = Path(__file__).resolve().parents[1] / "frontend" / "dist"
if (frontend / "index.html").is_file():
    app.mount("/", StaticFiles(directory=frontend, html=True), name="web")
