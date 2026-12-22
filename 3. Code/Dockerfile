# The web app and the API in one image.
#
# In production there is no Node process: `next build` writes a static export
# and FastAPI serves that folder from its own origin, which is why the browser
# needs neither CORS nor an API base URL. So the two "services" are one
# container, and the only thing that has to be got right is that the static
# build and the server agree on a path.
#
# What is NOT in here, on purpose: the engines and their data. They are a
# separate team's release (~360 MB) plus ~440 MB of price and asset packages,
# they are not in this repository, and this project's rule is that we never
# vendor or patch another team's engine. They are mounted read-only at run
# time and pointed at by environment variables, which is what config.py was
# already built for. See docker-compose.yml.
#
# Two targets:
#   --target web-only   the app, the sample dashboard and every stored run.
#                       Cannot start a new analysis. ~250 MB.
#   (default)           the above plus the interpreter the engines run under.
#                       ~1 GB, because the solver wheels are large.

# --- 1. the static export -------------------------------------------------
FROM node:22-slim AS web

WORKDIR /web
# Lockfile first: this layer is rebuilt only when dependencies actually
# change, not on every source edit.
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./
# NEXT_PUBLIC_API_URL is deliberately unset. It is inlined at build time, and
# in production the API is same-origin, so a value baked in here would send
# every request to whatever host happened to build the image.
RUN npm run build


# --- 2. the server --------------------------------------------------------
FROM python:3.13-slim AS web-only

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# curl is for the healthcheck below.
RUN apt-get update \
 && apt-get install -y --no-install-recommends curl \
 && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt /tmp/requirements-api.txt
RUN python -m venv /opt/venv-api \
 && /opt/venv-api/bin/pip install --upgrade pip \
 && /opt/venv-api/bin/pip install -r /tmp/requirements-api.txt

WORKDIR /srv
COPY backend/ /srv/api/
COPY --from=web /web/out /srv/web/out

# Everything config.py reads from the environment, stated here rather than
# left to whoever starts the container. A variable that silently defaults to a
# Windows desktop path is how a deployment ends up serving nothing.
# The engine release folder is named after the commit that built it
# (LPL_ENGINES_main_7c06241), on purpose: three different builds have shipped
# under the same zip name. So the container never names it. It expects the
# release mounted AT /engines, whatever the host calls it, and upgrading is
# changing one bind mount rather than rebuilding the image.
ENV WEB_DIR=/srv/web/out \
    JOBS_DIR=/srv/jobs \
    SLOW_ENGINE_PYTHON=/opt/venv-slow/bin/python \
    SLOW_ENGINE_ROOT=/engines/optimiser_transition_engine \
    PROJECTION_ENGINE_ROOT=/engines/retirement_engine \
    BACKTEST_ENGINE_ROOT=/engines/comparison_engine \
    COMPARISON_ENGINE_ROOT=/engines/comparison_engine/comparison_engine \
    PIPELINE_ROOT=/pipeline \
    OPTENGINE_DATA_ROOT=/data/optengine-data \
    LPL_ANNUITY_SYNTH_PKG=/data/annuity \
    LPL_ANNUITY_SYNTH_DATA_ROOT=/data/optengine-data \
    DEV_CORS=0

# Not root: the server writes only under JOBS_DIR, and nothing else in the
# image needs to be writable.
RUN useradd --create-home --uid 10001 app \
 && mkdir -p /srv/jobs \
 && chown -R app:app /srv/jobs

# Runs persist across restarts because they are files, not rows. Mount this or
# every finished analysis disappears with the container.
#
# AFTER the chown, not before: Docker discards changes made to a directory
# once it has been declared a volume, so the other order ships a jobs folder
# owned by root that the unprivileged server cannot write to -- and the first
# symptom is a run that fails at the moment it tries to save.
VOLUME ["/srv/jobs"]

EXPOSE 8000

# /v1/health reports which engine is plugged in, so a container that came up
# with the mounts missing says so instead of looking healthy.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8000/v1/health || exit 1

WORKDIR /srv/api
USER app
# One worker on purpose. A run is a folder on disk and progress is polled from
# it, but cancellation and the in-process job table are per-process, so a
# second worker would answer "cancel" for a run it has never heard of.
CMD ["/opt/venv-api/bin/uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]


# --- 3. the same server, able to run the engines --------------------------
#
# A second virtualenv, never a second set of packages in the first one. The
# server and the engines do not agree on numpy, and they are not supposed to:
# the engines are pinned to the optimiser's set (D-005, Python 3.13, numpy
# 2.3.4, scipy 1.18.1) and the API to its own. They never share a process --
# the server only ever learns an engine's location and interpreter and spawns
# it -- so two virtualenvs is the whole of the separation that is needed.
FROM web-only AS runtime

USER root
# libgomp is needed by the solvers the optimiser pulls in (highspy, clarabel,
# osqp) and is not in -slim. It is a runtime library, not a build tool: every
# pin below is a wheel, so there is no compiler in this image.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgomp1 \
 && rm -rf /var/lib/apt/lists/*

COPY backend/requirements-engines.txt /tmp/requirements-engines.txt
RUN python -m venv /opt/venv-slow \
 && /opt/venv-slow/bin/pip install --upgrade pip \
 && /opt/venv-slow/bin/pip install -r /tmp/requirements-engines.txt

USER app
