from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, self_service, tickets, users
from app.core.config import settings
from app.api import analytics, auth, drafts, integrations, reports, self_service, tickets, users

app = FastAPI(title=settings.app_name)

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
app.include_router(tickets.router)
app.include_router(self_service.router)
app.include_router(tickets.router)
app.include_router(drafts.router)
app.include_router(integrations.router)
app.include_router(reports.router)
app.include_router(analytics.router)

@app.get("/health")
def health():
    return {"status": "ok"}