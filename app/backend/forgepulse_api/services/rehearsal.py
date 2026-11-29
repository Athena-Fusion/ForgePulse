"""Identify the shipped coating exercise from its sensor and alarm tables."""

from .plant_csv import MappingError, source_table_digest


# Updated together with frontend/src/lib/coating-rehearsal.json.
_SENSOR_DIGEST = "fb6cfa6fc7d040675110b8e99648f23cb13e36c59da0efee90ecf1a8b75bcc89"
_ALARM_DIGEST = "c8f9a6530f895d3861c8bcde253674ed2367d587a4e26fad6bfdbc846b16be7a"


def known_rehearsal(sensor_csv: str | None, alarm_csv: str | None) -> bool:
    if not isinstance(sensor_csv, str):
        return False
    try:
        return (source_table_digest(sensor_csv, "传感器", expected_rows=4) == _SENSOR_DIGEST
                and (alarm_csv is None or source_table_digest(alarm_csv, "报警", expected_rows=2) == _ALARM_DIGEST))
    except MappingError:
        return False
