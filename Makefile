.PHONY: install test test-web lint check demo-data video

# Python 3.10, as in the Dockerfile.
install:
	python -m pip install -r requirements.txt

# Tests need no Docker, Postgres or Redis: placeholder settings are enough,
# and an empty REDIS_URL keeps a local .env from switching the limiter on.
test:
	POSTGRES_DB=test POSTGRES_USER=test POSTGRES_PASSWORD=test DB_HOST=localhost \
	DB_PORT=5432 SECRET_KEY=test-only ENCRYPTION_ALGO=HS256 REDIS_URL= \
	python -m pytest -q

# The dashboard page's own logic, with Node's built-in test runner (no packages).
test-web:
	node --test web/tests/*.test.mjs

# Re-record the sample data behind /?demo (takes a few minutes).
demo-data:
	POSTGRES_DB=demo POSTGRES_USER=demo POSTGRES_PASSWORD=demo DB_HOST=localhost \
	DB_PORT=5432 SECRET_KEY=demo ENCRYPTION_ALGO=HS256 REDIS_URL= \
	python scripts/record_demo.py

lint:
	pre-commit run --all-files

check: lint test test-web

# The demo video, GIF and poster into docs/demo/ (#155). Serves web/ on :8765 for the recording.
# Needs Node 20.10+, google-chrome and ffmpeg.
video:
	cd web && python3 -m http.server 8765 >/dev/null 2>&1 & pid=$$!; sleep 1; \
	node --experimental-websocket scripts/record-video.mjs $(or $(URL),http://localhost:8765/?demo) docs/demo; \
	status=$$?; kill $$pid; exit $$status
