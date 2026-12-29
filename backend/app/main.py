import logging
import threading
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import text

from app import jobs
from app.api import admin, agent, auth, benches, builds, pipelines, projects, results, runs
from app.api.deps import same_origin
from app.core import observe
from app.core.config import get_settings
from app.core.db import get_engine, session_scope
from app.services.errors import ServiceError
from app.services.runs import ONLINE

observe.set_up_logs(get_settings().log_json)
log = logging.getLogger(__name__)


def _own_timer(stop: threading.Event) -> None:
    """Does the work of Celery beat when there is no Celery."""
    while not stop.wait(20):
        jobs.tick()


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    settings.check()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    if settings.dev_login:
        log.warning("DEV_LOGIN: everybody who can open this page is an administrator")
    stop = threading.Event()
    if settings.job_backend == "inline":
        threading.Thread(target=_own_timer, args=(stop,), daemon=True).start()
    yield
    stop.set()


app = FastAPI(title="ECU smoke test", lifespan=lifespan, docs_url="/api/docs", redoc_url=None)
v1 = APIRouter(prefix="/api/v1", dependencies=[Depends(same_origin)])
for module in (auth, projects, pipelines, builds, results, runs, benches, admin, agent):
    v1.include_router(module.router)
app.include_router(v1)
app.middleware("http")(observe.watch)


@app.exception_handler(ServiceError)
def _service_error(_: Request, error: ServiceError) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=error.status)


@app.get("/api/health")
def health() -> dict:
    """The process works. It must not depend on the database, else a short problem there would
    restart all servers."""
    return {"ok": True}


@app.get("/api/ready")
def ready() -> dict:
    """The server can do its work."""
    with get_engine().connect() as connection:
        connection.execute(text("select 1"))
    return {"ok": True}


@app.get("/api/metrics")
def metrics() -> PlainTextResponse:
    """For Prometheus. The web server only lets the network of the containers in."""
    with session_scope() as s:
        return PlainTextResponse(observe.metrics(s, ONLINE.total_seconds()))
