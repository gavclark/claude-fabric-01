# Matches Fabric Runtime 2.0: Java 21, Python 3.13, Spark 4.1, Delta 4.2.
FROM ghcr.io/astral-sh/uv:0.13.10 AS uv

FROM eclipse-temurin:21-jre-noble
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_INSTALL_DIR=/opt/python \
    UV_LINK_MODE=copy \
    PATH=/opt/venv/bin:$PATH
WORKDIR /app

# Dependencies change rarely, so they get their own cached layers.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-install-project --no-cache
COPY docker/fetch_jars.py /tmp/fetch_jars.py
RUN python /tmp/fetch_jars.py

COPY . .
RUN uv sync --locked --no-cache
CMD ["pytest"]
