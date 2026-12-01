"""Tests for the asynchronous Thermal Vision API client."""

from unittest.mock import AsyncMock, Mock

import pytest

from custom_components.thermal_vision.client import (
    ThermalVisionClient,
    ThermalVisionData,
)


def _session(payload):
    response = Mock()
    response.json = AsyncMock(return_value=payload)
    request = Mock()
    request.__aenter__ = AsyncMock(return_value=response)
    request.__aexit__ = AsyncMock(return_value=None)
    session = Mock()
    session.get.return_value = request
    return session, response


async def test_async_call_uses_injected_session_and_decodes_payload():
    """Fetch parsed thermal values through the caller-provided session."""
    session, response = _session(
        {"data": "20.5,21", "temp": 25, "person_detected": True}
    )
    client = ThermalVisionClient("http://thermal.local", session)

    data = await client.async_call()

    assert data == ThermalVisionData([20.5, 21.0], 25.0, True)
    session.get.assert_called_once()
    assert session.get.call_args.args[0] == "http://thermal.local/raw"
    response.raise_for_status.assert_called_once()


@pytest.mark.parametrize(
    "payload",
    [
        None,
        [],
        {},
        {"data": None},
        {"data": [20]},
        {"data": "nan"},
        {"data": "inf"},
        {"data": "20", "temp": "hot"},
        {"data": "20", "temp": float("inf")},
    ],
)
async def test_async_call_rejects_malformed_or_non_finite_data(payload):
    """Reject malformed values instead of exposing invalid entity state."""
    session, _ = _session(payload)
    client = ThermalVisionClient("http://thermal.local", session)

    with pytest.raises((TypeError, ValueError)):
        await client.async_call()
