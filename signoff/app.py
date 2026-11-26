"""SignOff demo console: FastAPI backend + single-page front end."""
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .agents import get_service
from .config import WEB_DIR
from .hsp_client import HSPError

app = FastAPI(title="SignOff", description="Session-signed settlement on HSK Chain with HSP")


class TermsIn(BaseModel):
    rate_usd: float = 45.0
    days: int = 30


class AttestIn(BaseModel):
    session_id: str
    expert: str = "Dr. Kim (expert network)"


class PayIn(BaseModel):
    session_id: str


class GuardIn(BaseModel):
    case: str


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


@app.get("/api/state")
async def state() -> dict:
    return get_service().snapshot()


@app.post("/api/terms")
async def open_terms(body: TermsIn) -> dict:
    try:
        return await get_service().open_terms(body.rate_usd, body.days)
    except Exception as exc:  # noqa: BLE001 - surfaced to the operator verbatim
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/attest")
async def attest(body: AttestIn) -> dict:
    try:
        return await get_service().attest(body.session_id, body.expert)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/pay")
async def pay(body: PayIn) -> dict:
    try:
        return await get_service().pay(body.session_id)
    except (HSPError, ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/negative")
async def negative(body: GuardIn) -> dict:
    try:
        return await get_service().negative(body.case)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}
