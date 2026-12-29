.PHONY: install test lint check

# Python 3.10, as in the Dockerfile.
install:
	python -m pip install -r requirements.txt

# Tests need no Docker, Postgres or Redis: placeholder settings are enough,
# and an empty REDIS_URL keeps a local .env from switching the limiter on.
test:
	POSTGRES_DB=test POSTGRES_USER=test POSTGRES_PASSWORD=test DB_HOST=localhost \
	DB_PORT=5432 SECRET_KEY=test-only ENCRYPTION_ALGO=HS256 REDIS_URL= \
	python -m pytest -q

lint:
	pre-commit run --all-files

check: lint test
