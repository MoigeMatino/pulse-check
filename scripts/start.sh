#!/bin/sh
# The web service's start on Render (render.yaml): migrate, then serve on the
# port Render gives. A script, because Render passed a quoted `sh -c "..."`
# command to sh as one word.
set -e
alembic upgrade head
exec uvicorn app:app --host 0.0.0.0 --port "${PORT:-8000}"
