FROM python:3.11-slim
WORKDIR /tests
ENV PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN --mount=type=cache,target=/root/.cache/pip,sharing=locked pip install --retries 10 --timeout 60 -r requirements.txt
COPY *.py ./
CMD ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "."]
