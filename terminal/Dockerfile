FROM node:22.19.0-bookworm-slim@sha256:4a4884e8a44826194dff92ba316264f392056cbe243dcc9fd3551e71cea02b90 AS frontend
WORKDIR /build
COPY terminal/package*.json ./
RUN npm ci
COPY terminal/ ./
RUN npm run licenses && npm run build

FROM python:3.12-slim@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14 AS runtime
ENV PYTHONUNBUFFERED=1 PYTHON_DOTENV_DISABLED=1 LUMIBOT_DISABLE_DOTENV=1 \
    LUMIBOT_CACHE_FOLDER=/state/framework-cache MPLCONFIGDIR=/state/matplotlib \
    XDG_CACHE_HOME=/state/cache
WORKDIR /app
COPY terminal/requirements-linux-arm64.lock.txt /app/requirements-linux-arm64.lock.txt
RUN --mount=type=cache,target=/root/.cache/pip pip install --no-deps --requirement requirements-linux-arm64.lock.txt
COPY setup.py README.md LICENSE MANIFEST.in /app/
COPY lumibot /app/lumibot
COPY quant_lab /app/quant_lab
COPY requirements-quant.lock.txt /app/requirements-quant.lock.txt
COPY docs/quant_platform/UPSTREAM.json /app/docs/quant_platform/UPSTREAM.json
RUN --mount=type=cache,target=/root/.cache/pip pip install --no-build-isolation --no-deps . './quant_lab[terminal,research]' && python -m pip check
RUN useradd --create-home --uid 10001 researcher && \
    mkdir -p /state && chown -R researcher:researcher /state
COPY --from=frontend /build/dist /app/terminal/dist
USER researcher
ENV OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "from urllib.request import urlopen; urlopen('http://127.0.0.1:8765/api/v1/system/health', timeout=3)"
CMD ["python", "-m", "quant_lab.terminal", "--demo", "--host", "0.0.0.0", "--state-dir", "/state"]
