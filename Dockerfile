FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1

RUN apt-get update \
 && apt-get install -y --no-install-recommends git nodejs npm \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
RUN pip install --no-cache-dir -e ".[dev]"

COPY run.py ./
COPY tests ./tests

RUN git config --global --add safe.directory /app \
 && git config --global user.name "tg-ai-chater" \
 && git config --global user.email "bot@localhost"

VOLUME ["/app/data"]
CMD ["python", "run.py"]
