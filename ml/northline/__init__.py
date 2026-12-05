"""Northline half-hour corridor models, separate from the hourly UCI demonstration."""

from ml.northline.config import load_config

HORIZONS_MINUTES = tuple(load_config()["horizons_minutes"])
