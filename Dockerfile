FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt ./requirements.txt
RUN python -m pip install --no-cache-dir --disable-pip-version-check \
    -r requirements.txt

COPY app ./app
COPY alembic.ini ./alembic.ini
COPY migrations ./migrations

FROM base AS runtime

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

FROM docker:29.10.1-cli AS docker-cli

FROM base AS test

COPY requirements-dev.txt ./requirements-dev.txt
COPY pytest.ini ./pytest.ini
RUN python -m pip install --no-cache-dir --disable-pip-version-check \
    -r requirements-dev.txt

COPY --from=docker-cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker-cli /usr/local/libexec/docker/cli-plugins/docker-compose \
    /usr/local/libexec/docker/cli-plugins/docker-compose
COPY compose.yaml ./compose.yaml
COPY tests ./tests
CMD ["pytest", "-q", "-n", "4", "--dist=worksteal", "tests"]
