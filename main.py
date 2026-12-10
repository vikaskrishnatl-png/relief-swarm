"""FastAPI entry point for the Relief Swarm platform."""
import time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import briefing
from .agents import PlanningError, Swarm
from .models import ReliefRequest, WeatherUpdate

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
RATE_LIMIT, WINDOW_S = 60, 60.0
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
}


def create_app() -> FastAPI:
    app = FastAPI(title="Relief Swarm", version="1.0.0",
                  description="Multi-agent emergency supply coordination")
    app.state.swarm = Swarm()
    hits: dict[str, deque] = defaultdict(deque)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if request.method == "POST":
            ip = request.client.host if request.client else "unknown"
            window, now = hits[ip], time.monotonic()
            while window and now - window[0] > WINDOW_S:
                window.popleft()
            if len(window) >= RATE_LIMIT:
                return JSONResponse({"detail": "Too many requests, retry in a minute"}, status_code=429)
            window.append(now)
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        return response

    swarm: Swarm = app.state.swarm

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/api/state")
    def state() -> dict:
        return swarm.snapshot()

    @app.post("/api/weather")
    def weather(update: WeatherUpdate) -> dict:
        return {"rerouted": swarm.update_weather(update.node, update.rainfall_mm)}

    @app.post("/api/requests", status_code=201)
    def relief(req: ReliefRequest) -> dict:
        try:
            dispatch = swarm.plan(req.destination, req.item, req.quantity, req.priority.value)
        except PlanningError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return dispatch.__dict__

    @app.post("/api/dispatches/{dispatch_id}/complete")
    def complete(dispatch_id: str) -> dict:
        try:
            return swarm.complete(dispatch_id).__dict__
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Dispatch not found or already delivered") from exc

    @app.get("/api/briefing")
    def brief() -> dict:
        return briefing.generate(swarm.snapshot())

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app


app = create_app()
