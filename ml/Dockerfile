# Prediction API with the committed models and tables. Build from this directory:
#   docker build -t ejection-lab .
#   docker run --rm -p 8000:8000 ejection-lab
FROM python:3.13-slim-bookworm

# LightGBM's wheel links against the system OpenMP runtime.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir uv==0.11.*

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_NO_CACHE=1 UV_PYTHON_DOWNLOADS=never

# Dependencies first, so code changes do not reinstall them.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project

COPY src ./src
RUN uv sync --locked --no-dev

# Everything the manifest check hashes at startup.
COPY data_manifest.json ./
COPY artifacts ./artifacts
COPY reports ./reports

# Requests are tiny; extra threads only cost memory on a small host.
ENV PATH=/app/.venv/bin:$PATH OMP_NUM_THREADS=1 POLARS_MAX_THREADS=2 PORT=8000
RUN useradd --system app
USER app
EXPOSE 8000

# Hosts such as Render and Cloud Run choose the port through $PORT.
CMD ["sh", "-c", "exec uvicorn ejection_lab.api:app --host 0.0.0.0 --port $PORT"]
