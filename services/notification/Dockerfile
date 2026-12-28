FROM python:3.11-slim AS service
WORKDIR /app
ENV PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN --mount=type=cache,target=/root/.cache/pip,sharing=locked pip install --retries 10 --timeout 60 -r requirements.txt
COPY --from=common . common
COPY notification notification
CMD ["uvicorn", "notification.main:app", "--host", "0.0.0.0", "--port", "8005"]

# Built only for tests: docker-compose.test.yml
FROM service AS test
RUN --mount=type=cache,target=/root/.cache/pip,sharing=locked pip install --retries 10 --timeout 60 "pytest>=8,<10"
COPY tests tests
CMD ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"]
