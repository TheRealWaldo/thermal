"""Thermal Vision API client."""

from dataclasses import dataclass
import math
from urllib.parse import urljoin

from aiohttp import ClientSession, ClientTimeout


@dataclass(frozen=True)
class ThermalVisionData:
    """Data returned by a thermal sensor."""

    pixels: list[float]
    temperature: float | None
    person_detected: bool | None


class ThermalVisionClient:
    """Fetch thermal data from the device."""

    def __init__(
        self, base_url: str, session: ClientSession, timeout: float = 1
    ) -> None:
        """Initialize the client."""
        self._base_url = base_url
        self._session = session
        self._timeout = timeout

    async def async_call(self) -> ThermalVisionData:
        """Fetch and decode the device data."""
        async with self._session.get(
            urljoin(self._base_url, "raw"),
            timeout=ClientTimeout(total=self._timeout),
        ) as response:
            response.raise_for_status()
            decoded = await response.json()

        if not isinstance(decoded, dict) or not isinstance(decoded.get("data"), str):
            raise TypeError("Thermal sensor response must contain string pixel data")

        pixels = [float(value) for value in decoded["data"].split(",")]
        if not all(math.isfinite(value) for value in pixels):
            raise ValueError("Thermal sensor pixel temperatures must be finite")

        temperature = decoded.get("temp")
        if temperature is not None:
            if isinstance(temperature, bool) or not isinstance(
                temperature, (int, float)
            ):
                raise TypeError("Thermal sensor temperature must be numeric")
            temperature = float(temperature)
            if not math.isfinite(temperature):
                raise ValueError("Thermal sensor temperature must be finite")

        person_detected = decoded.get("person_detected")
        if person_detected is not None:
            person_detected = bool(person_detected)

        return ThermalVisionData(
            pixels=pixels,
            temperature=temperature,
            person_detected=person_detected,
        )
