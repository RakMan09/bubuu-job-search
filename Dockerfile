# Container for the JobSearch dashboard (Option B).
# Builds a self-contained image that serves the dashboard with server-side
# decisions. Works on any free container host (Render, Fly.io, HF Spaces, etc.).
FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt requirements-web.txt ./
RUN pip install --no-cache-dir -r requirements-web.txt

COPY . .

# Persist decisions here; mount a volume at /data on hosts that support it so
# they survive restarts (otherwise they live for the life of the container).
ENV JOBSEARCH_DB=/data/jobs.db \
    JOBSEARCH_JOBS=/app/output/jobs.json \
    PORT=8000
RUN mkdir -p /data

EXPOSE 8000
CMD ["sh", "-c", "uvicorn jobsearch.server:app --host 0.0.0.0 --port ${PORT}"]
