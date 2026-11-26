from datetime import UTC, datetime
from threading import BoundedSemaphore

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .config import DEFAULT_LIMITS
from .models import Notice, ScanRequest, ScanResult
from .scanner import scan_repository


router = APIRouter()
scan_slots = BoundedSemaphore(DEFAULT_LIMITS.concurrent_scans)


def failure(code: str, message: str) -> ScanResult:
    now = datetime.now(UTC)
    return ScanResult(status="failed", started_at=now, finished_at=now, error=Notice(code=code, message=message))


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.post(
    "/api/v1/scans", response_model=ScanResult,
    responses={
        413: {"model": ScanResult, "description": "Repository resource limit"},
        422: {"model": ScanResult, "description": "Invalid JSON or GitHub repository URL"},
        429: {"model": ScanResult, "description": "No scan slot available"},
        502: {"model": ScanResult, "description": "Repository acquisition or read failure"},
        503: {"model": ScanResult, "description": "Git CLI unavailable"},
        504: {"model": ScanResult, "description": "Timeout before useful coverage"},
    },
)
def scan(request: ScanRequest, response: Response) -> ScanResult:
    if not scan_slots.acquire(blocking=False):
        response.status_code = 429
        response.headers["Retry-After"] = "5"
        return failure("scan_slots_busy", "Scan capacity is busy. Retry later.")
    try:
        result, response.status_code = scan_repository(request.url)
        return result
    finally:
        scan_slots.release()


app = FastAPI(title="RepoCheck", version="0.1.0")
app.include_router(router)


@app.exception_handler(RequestValidationError)
async def invalid_request(_request: Request, _error: RequestValidationError) -> JSONResponse:
    result = failure("invalid_request", "Send a JSON object containing a non-empty URL up to 256 characters.")
    return JSONResponse(result.model_dump(mode="json"), status_code=422)
