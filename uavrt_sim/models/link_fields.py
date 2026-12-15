"""uavrt_sim's names for rf_prop's link result fields.

rf_prop renamed five LinkResult fields from tag and drone to transmitter (tx) and receiver (rx)
when it was split out (2026-12-15). uavrt_sim's files (the validation predictions, the SITL truth
log) keep their column names, so this maps each column to the field it comes from.
"""

from __future__ import annotations

# uavrt_sim column name: rf_prop LinkResult field
COLUMN_TO_FIELD = {
    "elevation_at_drone_deg": "elevation_at_rx_deg",
    "azimuth_drone_to_tag_deg": "azimuth_rx_to_tx_deg",
    "tag_ground_amsl_m": "tx_ground_amsl_m",
    "rx_height_above_tag_ground_m": "rx_height_above_tx_ground_m",
    "tag_cover_loss_db": "tx_cover_loss_db",
}


def value(result, column: str):
    """The value of a uavrt_sim column from an rf_prop LinkResult."""
    return getattr(result, COLUMN_TO_FIELD.get(column, column))
