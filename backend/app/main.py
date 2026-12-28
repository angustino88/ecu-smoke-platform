import logging
import threading
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from app import jobs
from app.api import admin, agent, auth, benches, builds, pipelines, projects, runs
from app.api.deps import same_origin
from app.core.config import get_settings
from app.services.errors import ServiceError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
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
for module in (auth, projects, pipelines, builds, runs, benches, admin, agent):
    v1.include_router(module.router)
app.include_router(v1)


@app.exception_handler(ServiceError)
def _service_error(_: Request, error: ServiceError) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=error.status)


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}
