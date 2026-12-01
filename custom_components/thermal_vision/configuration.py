"""Convert UI settings to platform configuration."""

from typing import Any

from homeassistant.const import CONF_HOST, CONF_PLATFORM

from .const import (
    CONF_BOTTOM,
    CONF_COLS,
    CONF_INTERPOLATE,
    CONF_LEFT,
    CONF_METHOD,
    CONF_PIXEL_SENSOR,
    CONF_RIGHT,
    CONF_ROI,
    CONF_ROWS,
    CONF_SENSOR,
    CONF_TOP,
    DOMAIN,
)

SENSOR_ROWS = "sensor_rows"
SENSOR_COLS = "sensor_cols"
INTERPOLATE_ROWS = "interpolate_rows"
INTERPOLATE_COLS = "interpolate_cols"
ROI_LEFT = "roi_left"
ROI_TOP = "roi_top"
ROI_RIGHT = "roi_right"
ROI_BOTTOM = "roi_bottom"


def platform_config(platform: str, settings: dict[str, Any]) -> dict[str, Any]:
    """Convert form fields to the existing platform configuration."""
    config = dict(settings)
    if platform in ("camera", "sensor"):
        config[CONF_SENSOR] = {
            CONF_ROWS: config.pop(SENSOR_ROWS),
            CONF_COLS: config.pop(SENSOR_COLS),
        }
    if platform == "sensor":
        roi_keys = (ROI_LEFT, ROI_TOP, ROI_RIGHT, ROI_BOTTOM)
        roi = {key: config.pop(key) for key in roi_keys if key in config}
        if roi:
            if len(roi) != 4:
                raise ValueError("All four region of interest boundaries are required")
            config[CONF_ROI] = {
                CONF_LEFT: roi[ROI_LEFT],
                CONF_TOP: roi[ROI_TOP],
                CONF_RIGHT: roi[ROI_RIGHT],
                CONF_BOTTOM: roi[ROI_BOTTOM],
            }
    if platform == "camera":
        config[CONF_INTERPOLATE] = {
            CONF_ROWS: config.pop(INTERPOLATE_ROWS),
            CONF_COLS: config.pop(INTERPOLATE_COLS),
            CONF_METHOD: config.pop(CONF_METHOD),
        }
        for key in (CONF_HOST, CONF_PIXEL_SENSOR):
            if not config.get(key):
                config.pop(key, None)
    config[CONF_PLATFORM] = DOMAIN
    return config
