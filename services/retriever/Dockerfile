FROM python:3.11-slim AS service
WORKDIR /app
ENV PYTHONUNBUFFERED=1 FASTEMBED_CACHE_PATH=/models
COPY requirements.txt .
RUN pip install --no-cache-dir --retries 10 --timeout 60 -r requirements.txt
# Download the embedding model now, so the service also starts without internet
COPY retriever/embedding.py retriever/embedding.py
RUN python -c "from retriever.embedding import FastEmbedder; FastEmbedder()"
# Kept apart from requirements.txt so its large downloads stay cached
COPY requirements-extra.txt .
RUN --mount=type=cache,target=/root/.cache/pip,sharing=locked pip install --retries 10 --timeout 60 -r requirements-extra.txt
COPY retriever retriever
CMD ["uvicorn", "retriever.main:app", "--host", "0.0.0.0", "--port", "8003"]

# Built only for tests: docker-compose.test.yml
FROM service AS test
RUN pip install --no-cache-dir --retries 10 --timeout 60 "pytest>=8,<10"
COPY tests tests
CMD ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"]
