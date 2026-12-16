import logging
import secrets
from pathlib import Path
from typing import Literal
from uuid import UUID

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.agents import Agents
from app.config import Settings
from app.fixtures import POLICY, SCENARIOS
from app.models import Approval, CreateCase
from app.service import WorkflowService
from app.store import BlobStore, Conflict, NotFound, SqliteStore

logging.basicConfig(level=logging.INFO)
# SDK HTTP logs may contain credential-bearing workflow URLs; never enable them for this sample.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("azure").setLevel(logging.WARNING)
STATIC = Path(__file__).parent / "static"


def create_app(settings=None, store=None, agents=None):
    settings = settings or Settings.from_env()
    credential = None
    if (
        settings.storage_url
        or settings.agent_mode == "foundry"
        or settings.orchestrator == "logicapps"
    ):
        from azure.identity import DefaultAzureCredential

        credential = DefaultAzureCredential()
    store = store or (
        BlobStore(settings.storage_url, credential)
        if settings.storage_url
        else SqliteStore(settings.database)
    )
    service = WorkflowService(settings, store, agents or Agents(settings, credential), credential)
    api = FastAPI(title="MemberFlow | synthetic multi-agent workflows", version="0.1.0")
    api.state.service = service
    api.mount("/static", StaticFiles(directory=STATIC), name="static")

    def require(expected):
        def check(x_api_key: str = Header(default="")):
            if expected and not secrets.compare_digest(x_api_key, expected):
                raise HTTPException(401, "A valid role-specific X-API-Key header is required")

        return check

    operator = Depends(require(settings.operator_key))
    approver = Depends(require(settings.approver_key))
    workflow = Depends(require(settings.workflow_key))

    @api.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self'; script-src 'self'; "
            "connect-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"
        )
        return response

    @api.exception_handler(NotFound)
    async def not_found(request, exc):
        return JSONResponse(status_code=404, content={"detail": "Case not found"})

    @api.exception_handler(Conflict)
    async def conflict(request, exc):
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @api.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC / "index.html")

    @api.get("/health")
    def health():
        return {
            "status": "ok",
            "agent_mode": settings.agent_mode,
            "orchestrator": settings.orchestrator,
            "synthetic_only": True,
        }

    @api.get("/api/scenarios", dependencies=[operator])
    def scenarios():
        return {"scenarios": SCENARIOS, "policy": POLICY}

    @api.post("/api/cases", status_code=202, dependencies=[operator])
    def create(payload: CreateCase, tasks: BackgroundTasks):
        case = service.create(payload.scenario)
        if settings.orchestrator == "local":
            tasks.add_task(service.run_local, case["id"])
        else:
            try:
                service.dispatch(case["id"])
            except RuntimeError as exc:
                raise HTTPException(
                    502, detail={"message": str(exc), "case_id": case["id"]}
                ) from None
        return {"case_id": case["id"], "status_url": f"/api/cases/{case['id']}"}

    @api.get("/api/cases/{case_id}", dependencies=[operator])
    def get(case_id: UUID):
        return service.get(str(case_id))

    @api.post("/api/cases/{case_id}/approval", dependencies=[approver])
    def approve(case_id: UUID, payload: Approval, tasks: BackgroundTasks):
        case = service.approve(str(case_id), payload)
        if settings.orchestrator == "local" and payload.decision == "approved":
            tasks.add_task(service.complete, str(case_id))
        return case

    @api.post("/internal/cases/{case_id}/agents/{role}", dependencies=[workflow])
    def stage(case_id: UUID, role: Literal["investigation", "policy", "recommendation"]):
        try:
            return service.stage(str(case_id), role)
        except ValueError:
            logging.getLogger(__name__).exception("Invalid agent output for case %s", case_id)
            raise HTTPException(502, "Agent returned invalid output; workflow must fail") from None

    @api.get("/internal/cases/{case_id}/context", dependencies=[workflow])
    def context(case_id: UUID):
        case = service.get(str(case_id))
        return {"request": case["request"], "policy": POLICY, "findings": case["stages"]}

    @api.post("/internal/cases/{case_id}/findings/{role}", dependencies=[workflow])
    def record(
        case_id: UUID, role: Literal["investigation", "policy", "recommendation"], payload: dict
    ):
        try:
            return service.record_finding(str(case_id), role, payload)
        except ValueError:
            raise HTTPException(422, "Invalid structured finding or evidence citation") from None

    @api.post("/internal/cases/{case_id}/request-approval", dependencies=[workflow])
    def request_approval(case_id: UUID):
        return service.request_approval(str(case_id))

    @api.get("/internal/cases/{case_id}/status", dependencies=[workflow])
    def status(case_id: UUID):
        case = service.get(str(case_id))
        return {"status": case["status"]}

    @api.post("/internal/cases/{case_id}/complete", dependencies=[workflow])
    def complete(case_id: UUID):
        return service.complete(str(case_id))

    @api.post("/internal/cases/{case_id}/fail", dependencies=[workflow])
    def fail(case_id: UUID):
        return service.fail(str(case_id))

    return api


app = create_app()
