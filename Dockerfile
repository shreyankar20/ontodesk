FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

RUN pip install "fastapi>=0.110" "uvicorn>=0.27" "python-multipart>=0.0.9" "rdflib>=7.0" "pyshacl>=0.25" "pyoxigraph>=0.4"

# Data sources: Excel files and PostgreSQL always; Snowflake unless it is built without (its driver is large):
#   docker compose build --build-arg WITH_SNOWFLAKE=0
ARG WITH_SNOWFLAKE=1
RUN pip install "psycopg[binary]>=3.1" "openpyxl>=3.1" \
    && if [ "$WITH_SNOWFLAKE" = "1" ]; then pip install "snowflake-connector-python>=3.7"; fi

RUN useradd --create-home --uid 1000 viewer \
    && mkdir -p /app/uploads /app/state /app/workspace /app/export \
    && chown viewer:viewer /app/uploads /app/state /app/workspace /app/export

# /app/workspace: the .ttl files (uploads land here) and their earlier versions (.ontodesk). Used automatically;
# mount a folder or a volume on it to keep the files. /app/state: unsaved drafts.
ENV ONTODESK_STATE_DIR=/app/state

COPY --chown=viewer:viewer src ./src
ENV PYTHONPATH=/app/src

USER viewer

# /app/uploads is only read once, to move files uploaded with an earlier release into the workspace.
VOLUME ["/app/workspace", "/app/state", "/app/uploads"]

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/files', timeout=4)"

CMD ["python", "-m", "ontodesk", "--host", "0.0.0.0", "--port", "8000"]
