"""Shared behavior for Thermal Vision entities."""

import logging

_LOGGER = logging.getLogger(__name__)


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
