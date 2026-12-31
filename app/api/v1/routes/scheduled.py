"""Start the periodic jobs on request, for hosts with no always-on scheduler.

On the free deployment (decision 023) a GitHub Actions schedule calls this
every 5 minutes for uptime checks, and daily for certificates. It starts the
same tasks Celery beat starts. With CELERY_EAGER=true they run in this
process, after the answer is sent; otherwise they go to the queue as usual.
"""

import hmac
from typing import Literal, Optional

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, status

from app.dependencies.settings import get_settings
from app.tasks.ssl_checker import periodic_ssl_check
from app.tasks.uptime_monitor import schedule_uptime_checks

router = APIRouter(tags=["scheduled"])

JOBS = {"checks": schedule_uptime_checks, "ssl": periodic_ssl_check}


@router.post(
    "/internal/run", status_code=status.HTTP_202_ACCEPTED, include_in_schema=False
)
def run_job(
    background: BackgroundTasks,
    job: Literal["checks", "ssl"] = "checks",
    authorization: Optional[str] = Header(None),
):
    token = get_settings().cron_token
    if not token:  # off unless configured: answer as if the route didn't exist
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    given = (authorization or "").encode()
    if not hmac.compare_digest(given, f"Bearer {token}".encode()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)
    background.add_task(JOBS[job].delay)
    return {"job": job, "status": "started"}
