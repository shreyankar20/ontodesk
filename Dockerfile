# The reasoner (ELK and HermiT, run through ROBOT) is a Java program: a small Java runtime is made for it here
# and copied into the image below. Keep the module list and the ROBOT version in step with packaging/fetch_fuseki.py.
FROM eclipse-temurin:21-jdk AS java
RUN jlink --add-modules java.base,java.compiler,java.desktop,java.logging,java.management,java.naming,java.net.http,java.rmi,java.scripting,java.security.jgss,java.sql,java.xml,java.instrument,jdk.unsupported,jdk.crypto.ec,jdk.zipfs,jdk.management \
    --strip-debug --no-man-pages --no-header-files --compress zip-6 --output /opt/jre
ADD --chmod=644 --checksum=sha256:53cd275c8e4c0dad1fc2c1c34174876795cd7d6b6926e1444adcbb0cb3c7ab26 \
    https://github.com/ontodev/robot/releases/download/v1.9.11/robot.jar /opt/robot.jar

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

RUN pip install "fastapi>=0.110" "uvicorn>=0.27" "python-multipart>=0.0.9" "rdflib>=7.0" "pyshacl>=0.25" "pyoxigraph>=0.4"

# Reading documents for terms: the text and layout of a PDF, the grammar of English and German (spaCy with a model
# for each), and how common a word is in ordinary language. Keep in step with pyproject.toml and packaging/build.py.
RUN pip install "pypdf>=4.0" "pdfplumber>=0.11" "spacy>=3.8,<3.9" "wordfreq>=3.1" \
    https://github.com/explosion/spacy-models/releases/download/en_core_web_md-3.8.0/en_core_web_md-3.8.0-py3-none-any.whl \
    https://github.com/explosion/spacy-models/releases/download/de_core_news_md-3.8.0/de_core_news_md-3.8.0-py3-none-any.whl

# Text in pictures and scanned pages: RapidOCR, with the model that recognises Latin script (English and German with
# umlauts). opencv comes without the screen parts, which this image has no libraries for. Keep the addresses and
# checksums in step with packaging/fetch_ocr.py.
RUN pip install "rapidocr-onnxruntime>=1.4,<2" \
    && pip uninstall -y opencv-python && pip install "opencv-python-headless>=4.8" \
    && mkdir -p /opt/ontodesk/ocr
ADD --chmod=644 --checksum=sha256:b20bd37c168a570f583afbc8cd7925603890efbcdc000a59e22c269d160b5f5a \
    https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv5/rec/latin_PP-OCRv5_rec_mobile.onnx /opt/ontodesk/ocr/latin_PP-OCRv5_rec_mobile.onnx
ADD --chmod=644 --checksum=sha256:3c0a8a79b612653c25f765271714f71281e4e955962c153e272b7b8c1d2b13ff \
    https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/paddle/PP-OCRv5/rec/latin_PP-OCRv5_rec_mobile/ppocrv5_latin_dict.txt /opt/ontodesk/ocr/ppocrv5_latin_dict.txt
ENV ONTODESK_OCR_DIR=/opt/ontodesk/ocr

# Data sources: Excel files, PostgreSQL and Oracle always; Snowflake and Databricks unless it is built without
# them (their drivers are large):
#   docker compose build --build-arg WITH_SNOWFLAKE=0 --build-arg WITH_DATABRICKS=0
ARG WITH_SNOWFLAKE=1
ARG WITH_DATABRICKS=1
RUN pip install "psycopg[binary]>=3.1" "openpyxl>=3.1" "oracledb>=2.0" \
    && if [ "$WITH_SNOWFLAKE" = "1" ]; then pip install "snowflake-connector-python>=3.7"; fi \
    && if [ "$WITH_DATABRICKS" = "1" ]; then pip install "databricks-sql-connector>=4.0"; fi

# Git, for working together through a repository (the desktop app uses the Git installed on the computer)
RUN apt-get update && apt-get install -y --no-install-recommends git openssh-client && rm -rf /var/lib/apt/lists/*

COPY --from=java /opt/jre /opt/ontodesk/jre
COPY --from=java /opt/robot.jar /opt/ontodesk/robot.jar
ENV ONTODESK_JAVA=/opt/ontodesk/jre/bin/java \
    ONTODESK_ROBOT_JAR=/opt/ontodesk/robot.jar

RUN useradd --create-home --uid 1000 viewer \
    && mkdir -p /app/uploads /app/state /app/workspace /app/export \
    && chown viewer:viewer /app/uploads /app/state /app/workspace /app/export

# /app/workspace: the .ttl files (uploads land here) and their earlier versions (.ontodesk). Used automatically;
# mount a folder or a volume on it to keep the files. /app/state: unsaved drafts.
ENV ONTODESK_STATE_DIR=/app/state

COPY --chown=viewer:viewer src ./src
ENV PYTHONPATH=/app/src

# The container starts as root only to see who owns the workspace folder, then runs the app as that user
# (docker/start.sh). Without a folder of the computer mounted, that is the user `viewer`.
COPY --chmod=755 docker/start.sh /usr/local/bin/ontodesk-start
ENTRYPOINT ["/usr/local/bin/ontodesk-start"]

# /app/uploads is only read once, to move files uploaded with an earlier release into the workspace.
VOLUME ["/app/workspace", "/app/state", "/app/uploads"]

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/files', timeout=4)"

CMD ["python", "-m", "ontodesk", "--host", "0.0.0.0", "--port", "8000"]
