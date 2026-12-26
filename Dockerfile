ARG PYTHON_IMAGE=python:3.12-slim-bookworm
FROM ${PYTHON_IMAGE}
ENV ORT_DISABLE_TELEMETRY=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 BIRDVIEW_HOME=/data BIRDVIEW_KEY_DIR=/keys PYTHONPATH=/app/src
WORKDIR /app
COPY requirements-tested.txt ./
RUN python -m pip install --no-cache-dir --only-binary=:all: -r requirements-tested.txt && python -m pip check
RUN mkdir -p /data /keys && chown 10001:10001 /data /keys && chmod 700 /keys
COPY LICENSE THIRD_PARTY_NOTICES.md ./
COPY src/birdview/ ./src/birdview/
COPY licenses/ ./licenses/
COPY scripts/collect_licenses.py scripts/media-sources.json ./scripts/
RUN python scripts/collect_licenses.py /opt/birdview-licenses
USER 10001:10001
RUN python -c "from birdview.core.inference import ort; from birdview.web.console import ASSETS, ROOT; assert all((ROOT / p).is_file() for p, _ in ASSETS.values())"
EXPOSE 8787
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8787/healthz', timeout=3).close()"]
ENTRYPOINT ["python", "-m", "birdview", "console", "--container"]
