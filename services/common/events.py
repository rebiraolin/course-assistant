"""Events over Redis Streams. Contract: contracts/asyncapi.yaml

One stream per event type. Every consuming service has its own group, so each
gets every event. An event is only marked as done after its handler succeeds,
which means it can arrive twice but is not lost when a service restarts.
"""

import json
import logging
import threading
from collections.abc import Callable
from datetime import datetime, timezone
from uuid import uuid4

from redis import Redis, RedisError, ResponseError

KEEP_PER_STREAM = 10_000
log = logging.getLogger("uvicorn.error")

Handler = Callable[[dict], None]


class EventsUnavailable(Exception):
    """Redis did not accept the event."""


class EventPublisher:
    def __init__(self, url: str) -> None:
        self._redis = Redis.from_url(url, socket_timeout=3, socket_connect_timeout=3)

    def publish(self, event_type: str, data: dict) -> None:
        event = {
            "event_id": str(uuid4()),
            "type": event_type,
            "occurred_at": datetime.now(timezone.utc).isoformat(),
            "data": data,
        }
        try:
            self._redis.xadd(
                event_type, {"event": json.dumps(event)}, maxlen=KEEP_PER_STREAM, approximate=True
            )
        except RedisError as error:
            raise EventsUnavailable("The event service is not responding") from error


class EventConsumer:
    """Calls a handler for each event, in a background thread."""

    RETRY_SECONDS = 2.0

    def __init__(self, url: str, group: str, handlers: dict[str, Handler]) -> None:
        self._redis = Redis.from_url(
            url, socket_timeout=10, socket_connect_timeout=3, decode_responses=True
        )
        self._group = group
        self._handlers = handlers
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name=f"{group}-events", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self._create_groups()
                while not self._stop.is_set():
                    self._read("0")  # events that were delivered but not finished
                    self._read(">", block=1000)  # new events
            except Exception as error:  # Redis or the database is down: try again
                log.warning("Events paused, will retry: %s", type(error).__name__)
                self._stop.wait(self.RETRY_SECONDS)

    def _create_groups(self) -> None:
        for stream in self._handlers:
            try:
                self._redis.xgroup_create(stream, self._group, id="0", mkstream=True)
            except ResponseError as error:
                if "BUSYGROUP" not in str(error):  # it exists already
                    raise

    def _read(self, position: str, block: int | None = None) -> None:
        streams = dict.fromkeys(self._handlers, position)
        batches = self._redis.xreadgroup(self._group, "main", streams, count=50, block=block)
        for stream, entries in batches or []:
            for entry_id, fields in entries:
                self._handle(stream, fields)
                self._redis.xack(stream, self._group, entry_id)

    def _handle(self, stream: str, fields: dict | None) -> None:
        try:
            event = json.loads(fields["event"])
            self._handlers[stream](event)
        except (ValueError, KeyError, TypeError) as error:
            # Trying again cannot repair a malformed event, so skip it
            log.error("Skipping a malformed %s event: %r", stream, error)
