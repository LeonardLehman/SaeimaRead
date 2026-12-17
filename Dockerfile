FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8731
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir --timeout 120 --retries 8 -r requirements.txt

COPY saeimaread/ saeimaread/
COPY app/ app/
COPY sittings.json .
COPY data/annotations/ data/annotations/

EXPOSE 8731
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request,os;urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/api/meta')"
# serve from the container's own disk: a database read through a Windows/macOS folder mount is ~6x slower.
# ./data/saeima.db (built by `docker compose run --rm update`) is copied in on every start.
ENV SAEIMA_DB=/tmp/saeima.db
CMD ["sh", "-c", "if [ ! -f /app/data/saeima.db ]; then echo 'No data/saeima.db yet: build it with  docker compose run --rm update  (or launch.cmd --update)' >&2; exit 1; fi; cp /app/data/saeima.db $SAEIMA_DB && exec uvicorn app.server:app --host 0.0.0.0 --port ${PORT}"]
