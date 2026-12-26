"""All calls from the screens to our services."""

import os

import httpx

AUTH = os.environ.get("AUTH_URL", "http://localhost:8001")
INGESTION = os.environ.get("INGESTION_URL", "http://localhost:8002")
ANSWER = os.environ.get("ANSWER_URL", "http://localhost:8004")
NOTIFICATION = os.environ.get("NOTIFICATION_URL", "http://localhost:8005")
REPORT = os.environ.get("REPORT_URL", "http://localhost:8006")


class ApiError(Exception):
    """A request failed. The message can be shown to the user."""


# What to tell the user when a service refuses one of these fields
FIELD_HELP = {
    "email": "Enter a valid email address.",
    "password": "The password must have 8 to 200 characters.",
    "full_name": "Enter your full name.",
    "question": "Enter a question of at most 1000 characters.",
}


class LoginRequired(Exception):
    """The session has ended, so the user must log in again."""


def _request(method: str, url: str, timeout: float = 15, **options) -> httpx.Response:
    try:
        response = httpx.request(method, url, timeout=timeout, **options)
    except httpx.HTTPError as error:
        raise ApiError("A service is not responding. Please try again.") from error
    if response.is_error:
        try:
            detail = response.json()["detail"]
        except (ValueError, KeyError, TypeError):
            detail = None
        message = detail if isinstance(detail, str) else _explain(detail)
        if response.status_code == 401 and "headers" in options:
            raise LoginRequired(message)
        raise ApiError(message)
    return response


def _explain(problems: object) -> str:
    """Turn FastAPI's list of validation problems into a sentence per field."""
    fields = [item["loc"][-1] for item in problems] if isinstance(problems, list) else []
    help_texts = [FIELD_HELP[name] for name in dict.fromkeys(fields) if name in FIELD_HELP]
    return " ".join(help_texts) or "Please check what you entered."


def register(email: str, password: str, full_name: str) -> None:
    body = {"email": email, "password": password, "full_name": full_name}
    _request("POST", f"{AUTH}/auth/register", json=body)


def login(email: str, password: str) -> "Session":
    body = {"email": email, "password": password}
    return Session(_request("POST", f"{AUTH}/auth/login", json=body).json()["access_token"])


class Session:
    """Everything a logged-in user can do."""

    def __init__(self, token: str) -> None:
        self._headers = {"Authorization": f"Bearer {token}"}
        self.user: dict = self._send("GET", f"{AUTH}/auth/me").json()

    def _send(self, method: str, url: str, **options) -> httpx.Response:
        return _request(method, url, headers=self._headers, **options)

    @property
    def is_instructor(self) -> bool:
        return self.user["role"] == "instructor"

    def logout(self) -> None:
        self._send("POST", f"{AUTH}/auth/logout")

    def list_documents(self) -> list[dict]:
        return self._send("GET", f"{INGESTION}/documents").json()

    def upload_document(self, name: str, content: bytes, topic: str) -> None:
        files = {"file": (name, content, "application/pdf")}
        self._send(
            "POST", f"{INGESTION}/documents", timeout=60, files=files, data={"topic": topic}
        )

    def delete_document(self, document_id: str) -> None:
        self._send("DELETE", f"{INGESTION}/documents/{document_id}")

    def ask(self, question: str) -> dict:
        return self._send(
            "POST", f"{ANSWER}/ask", timeout=180, json={"question": question}
        ).json()

    def rate(self, answer_id: str, helpful: bool) -> None:
        rating = "helpful" if helpful else "not_helpful"
        self._send("PUT", f"{ANSWER}/answers/{answer_id}/rating", json={"rating": rating})

    def list_alerts(self, unread_only: bool = False) -> list[dict]:
        params = {"unread_only": unread_only}
        return self._send("GET", f"{NOTIFICATION}/notifications", params=params).json()

    def mark_as_read(self, alert_id: str) -> None:
        self._send("PUT", f"{NOTIFICATION}/notifications/{alert_id}/read")

    def usage_report(self, filters: dict) -> dict:
        return self._send("GET", f"{REPORT}/reports/usage", params=filters).json()

    def export_report(self, filters: dict, file_format: str) -> bytes:
        params = {**filters, "format": file_format}
        return self._send(
            "GET", f"{REPORT}/reports/usage/export", timeout=60, params=params
        ).content
