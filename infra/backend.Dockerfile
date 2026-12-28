FROM python:3.14-slim-trixie

RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --create-home app && mkdir /data && chown app:app /data \
    && git config --system --add safe.directory '*'
WORKDIR /srv
COPY backend/requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock
COPY framework/ /framework/
RUN pip install --no-cache-dir --no-deps /framework
COPY backend/ .

USER app
ENV PYTHONUNBUFFERED=1 DATA_DIR=/data JOB_BACKEND=celery
VOLUME /data
# An agent keeps one request open while it waits, so do not wait for the end of all requests.
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "5"]
