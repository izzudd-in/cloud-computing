# python:3.12-alpine and its digest are pinned together. Update both at once.
FROM python:3.12-alpine@sha256:3ed2b2d6f92e4b4fce1ae0ea0e6759f05799626387ec288962e947565ab7d3dc AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /srv

FROM base AS packages
COPY requirements.txt .
RUN pip install --no-cache-dir --require-hashes --only-binary :all: --prefix /packages -r requirements.txt \
    && python -m compileall -q /packages

# Lint and tests: scripts/test.sh builds and runs this stage.
FROM base AS test
COPY --from=packages /packages /usr/local
COPY requirements-dev.txt .
RUN pip install --no-cache-dir --root-user-action ignore --require-hashes --only-binary :all: -r requirements-dev.txt
COPY . .
CMD ["sh", "-c", "ruff check --no-cache . && ruff format --no-cache --check . && pytest -p no:cacheprovider"]

# The image that is shipped.
FROM base AS app
COPY --from=packages /packages /usr/local
COPY app app
RUN python -m compileall -q app && adduser -D -H -u 10001 notes
USER notes
ARG GIT_SHA=dev
ENV APP_VERSION=$GIT_SHA
LABEL org.opencontainers.image.revision=$GIT_SHA \
      org.opencontainers.image.source=https://github.com/izzudd-in/cloud-computing
EXPOSE 8000
# exec form: uvicorn is PID 1 and receives SIGTERM itself. It then stops accepting
# connections and finishes requests in progress, inside the 10 seconds Docker allows.
CMD ["uvicorn", "--factory", "app.main:from_environment", "--host", "0.0.0.0", "--port", "8000", \
     "--no-access-log", "--no-server-header", "--timeout-graceful-shutdown", "8"]
