import os

from celery import Celery
from celery.schedules import crontab

# Redis carries the jobs (broker) and keeps their results (backend); RabbitMQ
# was dropped to run one service fewer (decision 011).
BROKER_URL = os.getenv("CELERY_BROKER_URL")
RESULT_BACKEND = os.getenv("CELERY_RESULT_BACKEND")

celery_app = Celery(
    "worker",
    broker=BROKER_URL,
    backend=RESULT_BACKEND,
    # The modules that define tasks. Listing the package alone (app.tasks)
    # registers nothing, because its __init__ imports none of them.
    include=[
        "app.tasks.ssl_checker",
        "app.tasks.uptime_monitor",
        "app.tasks.notifier",
        "app.tasks.explainer",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    result_expires=3600,
)

# With no worker running (the free deployment, decision 023), tasks run where
# they are called instead of going to a queue: no Redis needed.
if os.getenv("CELERY_EAGER", "").lower() == "true":
    celery_app.conf.task_always_eager = True

celery_app.conf.beat_schedule = {
    # SSL Check Task (runs daily at midnight)
    "periodic-ssl-check": {
        "task": "app.tasks.ssl_checker.periodic_ssl_check",
        "schedule": crontab(hour=0, minute=0),  # Run daily at midnight
    },
    # Uptime check task (runs every 5 minutes)
    "schedule-uptime-checks-every-5-minutes": {
        "task": "app.tasks.uptime_monitor.schedule_uptime_checks",
        "schedule": crontab(minute="*/5"),
    },
}

# Configure directory path to celerybeat-schedule file(file used by
# Celery Beat to store the state of periodic tasks)
celery_app.conf.beat_schedule_filename = "/var/run/celery/celerybeat-schedule"
