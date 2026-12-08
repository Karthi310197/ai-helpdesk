from fastapi import FastAPI

from app.api import auth, tickets, users
from app.core.config import settings

app = FastAPI(title=settings.app_name)

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(tickets.router)


@app.get("/health")
def health():
    return {"status": "ok"}
