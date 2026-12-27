import re

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import (
    analytics,
    articles,
    attachments,
    auth,
    catalog,
    changes,
    drafts,
    groups,
    integrations,
    interactions,
    problems,
    reports,
    self_service,
    sla,
    tickets,
    users,
)
from app.core.business_calendar import validate_settings as validate_calendar_settings
from app.core.config import settings
from app.core.startup_checks import enforce

enforce(settings)  # raises in production if the configuration is unsafe
validate_calendar_settings(settings)  # raises with a clear message if the SLA settings are wrong

IS_PRODUCTION = settings.environment == "production"
MAX_BODY_BYTES = 1_000_000
UPLOAD_PATH = re.compile(r"^/tickets/\d+/attachments/?$")
MAX_UPLOAD_REQUEST_BYTES = settings.upload_max_bytes + 300_000  # the image plus form overhead

app = FastAPI(
    title=settings.app_name,
    docs_url=None if IS_PRODUCTION else "/docs",
    redoc_url=None if IS_PRODUCTION else "/redoc",
    openapi_url=None if IS_PRODUCTION else "/openapi.json",
)


@app.middleware("http")
async def basic_protections(request: Request, call_next):
    is_upload = request.method == "POST" and UPLOAD_PATH.match(request.url.path) is not None
    # Uploads may be larger, but their size must be declared up front
    if is_upload and "chunked" in request.headers.get("transfer-encoding", "").lower():
        return JSONResponse({"detail": "Content-Length is required for uploads"}, status_code=411)
    limit = MAX_UPLOAD_REQUEST_BYTES if is_upload else MAX_BODY_BYTES
    length = request.headers.get("content-length", "")
    if length.isdigit() and int(length) > limit:
        return JSONResponse({"detail": "Request too large"}, status_code=413)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    return response


origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=False,  # we use a Bearer header, not cookies
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(groups.router)
app.include_router(articles.router)
app.include_router(catalog.router)
app.include_router(tickets.router)
app.include_router(attachments.router)
app.include_router(self_service.router)
app.include_router(drafts.router)
app.include_router(integrations.router)
app.include_router(reports.router)
app.include_router(analytics.router)
app.include_router(sla.router)
app.include_router(problems.router)
app.include_router(changes.router)
app.include_router(interactions.router)


@app.get("/health")
def health():
    return {"status": "ok"}
