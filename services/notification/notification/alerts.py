"""Turns events into alerts. To alert about something new, add a handler here."""

from common.events import Handler

from notification.repository import NotificationRepository


def create_handlers(repository: NotificationRepository) -> dict[str, Handler]:
    def document_ready(event: dict) -> None:
        document = event["data"]
        repository.add(
            event["event_id"],
            None,  # everyone
            "New course material",
            f"{document['file_name']} ({document['topic']}) is ready to search.",
            event["occurred_at"],
        )

    def document_failed(event: dict) -> None:
        document = event["data"]
        repository.add(
            event["event_id"],
            document["uploaded_by"],
            "Upload failed",
            f"{document['file_name']}: {document['reason']}.",
            event["occurred_at"],
        )

    return {"document.ready": document_ready, "document.failed": document_failed}
