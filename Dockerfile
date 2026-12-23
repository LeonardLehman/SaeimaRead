FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8731
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir --timeout 120 --retries 8 -r requirements.txt

COPY saeimaread/ saeimaread/
COPY app/ app/
COPY sittings.json .
COPY data/annotations/ data/annotations/
RUN python -m compileall -q saeimaread app

EXPOSE 8731
# often while starting, then rarely: each check starts a Python
HEALTHCHECK --interval=5m --timeout=5s --start-period=90s --start-interval=5s CMD python -c "import urllib.request,os;urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/api/meta')"
# serve from the container's own disk: a database read through a Windows/macOS folder mount is ~6x slower.
# saeimaread.live copies ./data/saeima.db (built by `docker compose run --rm update`) in when it has changed.
ENV SAEIMA_DB=/tmp/saeima.db
CMD ["sh", "-c", "python -m saeimaread.live && exec uvicorn app.server:app --host 0.0.0.0 --port ${PORT}"]
