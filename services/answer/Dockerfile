FROM python:3.11-slim AS service
WORKDIR /app
ENV PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir --retries 10 --timeout 60 -r requirements.txt
# Kept apart from requirements.txt so its large downloads stay cached
COPY requirements-extra.txt .
RUN --mount=type=cache,target=/root/.cache/pip,sharing=locked pip install --retries 10 --timeout 60 -r requirements-extra.txt
COPY --from=common . common
COPY answer answer
CMD ["uvicorn", "answer.main:app", "--host", "0.0.0.0", "--port", "8004"]

# Built only for tests: docker-compose.test.yml
FROM service AS test
RUN pip install --no-cache-dir --retries 10 --timeout 60 "pytest>=8,<10"
COPY tests tests
CMD ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"]
