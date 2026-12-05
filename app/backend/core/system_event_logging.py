from __future__ import annotations

import logging
import queue
import threading
from datetime import datetime, timezone
from typing import Any

from core.observability import ObservabilitySettings, current_trace_identifiers
from mongo_table_connecters.system_events import insert_system_event

_event_queue: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=1000)
_worker_started = False
_worker_lock = threading.Lock()


def _error_category(record: logging.LogRecord) -> str:
    logger_name = str(record.name or "").casefold()
    exception_name = (
        record.exc_info[0].__name__.casefold()
        if record.exc_info and record.exc_info[0]
        else ""
    )
    if "opentelemetry" in logger_name:
        return "observability_export"
    if "auth" in logger_name or "auth" in exception_name:
        return "authentication"
    if "accesscontrol" in exception_name or "permission" in exception_name:
        return "authorization"
    if "validation" in exception_name or "badrequest" in exception_name:
        return "validation"
    if "mongo" in logger_name or "pymongo" in logger_name:
        return "database"
    if "openai" in logger_name or "api" in exception_name:
        return "model_provider"
    if "timeout" in exception_name or "connection" in exception_name:
        return "connection"
    return "application"


class MetadataErrorHandler(logging.Handler):
    """Queue metadata-only application errors without blocking request handling."""

    def __init__(self, settings: ObservabilitySettings):
        super().__init__(level=logging.ERROR)
        self.settings = settings
        self._system_operations_handler = True

    def emit(self, record: logging.LogRecord) -> None:
        try:
            event = {
                "event_type": "application_error",
                "severity": record.levelname,
                "category": _error_category(record),
                "service": self.settings.service_name,
                "environment": self.settings.environment,
                "version": self.settings.service_version,
                "logger": record.name,
                "exception_type": (
                    record.exc_info[0].__name__
                    if record.exc_info and record.exc_info[0]
                    else ""
                ),
                "created_at": datetime.fromtimestamp(record.created, timezone.utc),
                **current_trace_identifiers(),
            }
            _event_queue.put_nowait(event)
        except Exception:
            # Operations capture must never interrupt the application or recurse into logging.
            return


def _persist_events() -> None:
    while True:
        event = _event_queue.get()
        try:
            insert_system_event(event)
        except Exception:
            pass
        finally:
            _event_queue.task_done()


def configure_system_event_logging(settings: ObservabilitySettings) -> None:
    global _worker_started
    root_logger = logging.getLogger()
    if not any(
        getattr(handler, "_system_operations_handler", False)
        for handler in root_logger.handlers
    ):
        root_logger.addHandler(MetadataErrorHandler(settings))
    with _worker_lock:
        if not _worker_started:
            threading.Thread(
                target=_persist_events,
                name="system-event-writer",
                daemon=True,
            ).start()
            _worker_started = True
