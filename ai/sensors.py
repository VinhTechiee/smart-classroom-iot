"""Publish trends and PIR activity from the classroom's sensor windows."""

from ai.humidity import MODEL_VERSION, HumidityDetector, HumidityModel, ReadingWindow, trend_features


SENSOR_MODEL_VERSION = "scaled-centroid-v1"
# Each entry gives the telemetry key, firmware reading limits, and model units per sensor unit.
NUMERIC_SENSORS = {
    "temperature": ("aiTemperatureEvent", -40, 85, 3.0),
    "light": ("aiLightEvent", 0, 4095, 0.03),
    "distance": ("aiDistanceEvent", 2, 400, 0.6),
}
ANALYSIS_SOURCES = {
    "aiEvent": "humidity",
    **{settings[0]: field for field, settings in NUMERIC_SENSORS.items()},
    "pirActivity": "motion",
}


class SensorAnalysis:
    def __init__(self, model: HumidityModel, *, extended: bool, keep_latest: bool = False):
        self.model = model
        self.humidity = HumidityDetector(model, keep_latest=keep_latest)
        self.sensor_windows = {
            field: ReadingWindow(keep_latest=keep_latest) for field in NUMERIC_SENSORS
        } if extended else {}
        self.motion_window = ReadingWindow(keep_latest=keep_latest) if extended else None

    def observe(self, values: dict, timestamp_ms: int) -> dict[str, str]:
        events = {}
        humidity_event = self.humidity.observe(values.get("humidity"), timestamp_ms)
        if humidity_event is not None:
            events.update(aiEvent=humidity_event, aiModel=MODEL_VERSION)

        for field, window in self.sensor_windows.items():
            event_key, lower, upper, scale = NUMERIC_SENSORS[field]
            value = values.get(field)
            if type(value) not in (int, float) or not lower <= value <= upper:
                value = None
            readings = window.observe(value, timestamp_ms)
            if readings is None:
                continue

            change, step = trend_features(readings)
            label = self.model.predict_features((change * scale, step * scale))
            events[event_key] = label.removeprefix("humidity_")
            events["aiSensorModel"] = SENSOR_MODEL_VERSION

        if self.motion_window is not None:
            motion = values.get("motion")
            readings = self.motion_window.observe(motion if type(motion) is bool else None, timestamp_ms)
            if readings is not None:
                if all(readings):
                    events["pirActivity"] = "continuous_motion"
                elif any(readings):
                    events["pirActivity"] = "intermittent_motion"
                else:
                    events["pirActivity"] = "no_motion"
        return events
