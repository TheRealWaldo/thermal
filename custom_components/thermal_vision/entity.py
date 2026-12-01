"""Shared behavior for Thermal Vision entities."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import timedelta
import logging

_LOGGER = logging.getLogger(__name__)


class ThermalVisionUpdateThrottle:
    """Throttle asynchronous updates without allowing overlapping requests."""

    def __init__(self, interval: timedelta) -> None:
        """Initialize the throttle."""
        self._interval = interval.total_seconds()
        self._lock = asyncio.Lock()
        self._last_call: float | None = None

    async def async_call(
        self, update: Callable[[], Awaitable[None]], no_throttle: bool = False
    ) -> None:
        """Run an update if its minimum interval has elapsed."""
        async with self._lock:
            now = asyncio.get_running_loop().time()
            if (
                not no_throttle
                and self._last_call is not None
                and now - self._last_call < self._interval
            ):
                return
            self._last_call = now
            await update()


class ThermalVisionAvailability:
    """Track connection availability and log transitions."""

    _attr_available = True
    _name: str | None

    @property
    def available(self) -> bool:
        """Return whether the latest update succeeded."""
        return self._attr_available

    def _connection_failed(self, error: Exception) -> None:
        if self._attr_available:
            _LOGGER.info("%s is unavailable: %s", self._name, error)
        self._attr_available = False

    def _connection_restored(self) -> None:
        if not self._attr_available:
            _LOGGER.info("%s is available again", self._name)
        self._attr_available = True
