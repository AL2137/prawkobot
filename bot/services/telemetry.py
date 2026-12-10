"""Telemetria do Application Insights (NFR-15) przez Azure Monitor OpenTelemetry.

Bez APPLICATIONINSIGHTS_CONNECTION_STRING zdarzenia trafiają tylko do logów aplikacji.
Własne zdarzenia (np. ExamFinished, OpenAICall, TurnHandled) są widoczne w tabeli customEvents.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional

_events_logger = logging.getLogger("prawkobot.events")
_enabled = False


def configure(connection_string: str) -> bool:
    global _enabled
    if not connection_string:
        return False
    try:
        from azure.monitor.opentelemetry import configure_azure_monitor
    except ImportError:
        logging.getLogger(__name__).warning(
            "Brak pakietu azure-monitor-opentelemetry, telemetria Application Insights wyłączona"
        )
        return False
    configure_azure_monitor(
        connection_string=connection_string,
        logger_name="prawkobot",
        enable_live_metrics=True,
    )
    _enabled = True
    return True


def track_event(name: str, properties: Optional[Dict[str, Any]] = None) -> None:
    """Rejestruje własne zdarzenie. Atrybut microsoft.custom_event.name sprawia, że eksporter
    Azure Monitor zapisuje wpis jako customEvent, a nie jako zwykły ślad (trace)."""
    extra: Dict[str, Any] = {"microsoft.custom_event.name": name}
    for key, value in (properties or {}).items():
        extra[key] = value if isinstance(value, (str, int, float, bool)) else str(value)
    _events_logger.info(name, extra=extra)


def is_enabled() -> bool:
    return _enabled
