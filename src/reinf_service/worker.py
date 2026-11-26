from __future__ import annotations

import logging
import time

from .config import settings
from .db import Base, SessionLocal, engine
from .reinf_client import ReinfClient
from .services import WorkerService
from .signing import load_a1_certificate

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("reinf-worker")


def run_once(service: WorkerService) -> bool:
    job = service.claim_next_job()
    if not job:
        return False
    try:
        service.process(job)
        logger.info("job %s (%s) completed", job.id, job.kind)
    except Exception:
        logger.exception("job %s (%s) failed", job.id, job.kind)
    return True


def run() -> None:
    Base.metadata.create_all(bind=engine)
    client = None
    if not settings.auth_enabled:
        if not settings.pfx_path:
            raise RuntimeError("REINF_PFX_PATH is required by the worker in local mode")
        certificate = load_a1_certificate(settings.pfx_path, settings.pfx_password)
        client = ReinfClient(settings.base_url, certificate)
    elif not settings.secrets_key:
        raise RuntimeError("REINF_SECRETS_KEY is required by the worker")
    logger.info("worker started for %s", settings.environment)
    while True:
        with SessionLocal() as session:
            worked = run_once(WorkerService(session, client))
        if not worked:
            time.sleep(settings.worker_poll_seconds)


if __name__ == "__main__":
    run()
