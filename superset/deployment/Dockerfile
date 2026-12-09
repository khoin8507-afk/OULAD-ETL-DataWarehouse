ARG SUPERSET_BASE
FROM ${SUPERSET_BASE}
ARG EXPECTED_PYTHON
USER root
COPY check_image.py /opt/g6/check_image.py
RUN python /opt/g6/check_image.py before "${EXPECTED_PYTHON}"
RUN uv pip install --python /app/.venv/bin/python --no-cache --no-deps duckdb==1.5.4 duckdb-engine==0.17.0 psycopg2-binary==2.9.11
RUN uv pip check --python /app/.venv/bin/python && python /opt/g6/check_image.py after "${EXPECTED_PYTHON}"
USER superset
