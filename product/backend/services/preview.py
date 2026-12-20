"""Presentation-only synthetic telemetry; never imports serial or acquisition."""
import math
import time

from ..collection_protocol import DEFAULT_RECOVERY_S, SCORE_PHASE_DURATIONS, collection_protocol


CHANNELS = (
    ("tgs2602", "TGS2602", "A0", "V", 1.25, .07, "#167866"),
    ("mq3_1", "MQ3 #1", "A1", "V", .65, .04, "#3972c3"),
    ("mq135_2", "MQ135 #2", "A2", "V", .4, .03, "#8b60bf"),
    ("mq3_2", "MQ3 #2", "A3", "V", 2.1, .08, "#cf8540"),
    ("gas", "BME688 · Gas", "BME", "kΩ", 84, 2, "#23929e"),
    ("temperature", "Nhiệt độ", "BME", "°C", 29, .2, "#ce6565"),
    ("humidity", "Độ ẩm", "BME", "%RH", 68, .5, "#698b36"),
    ("pressure", "Áp suất", "BME", "hPa", 1011, .4, "#717baa"),
)


def snapshot():
    end = int(time.time())
    channels = []
    for i, (key, label, source, unit, baseline, amplitude, color) in enumerate(CHANNELS):
        values = [round(baseline + amplitude * math.sin(t / 8 + i)
                        + amplitude / 4 * math.sin(t / 2.3 + i), 4) for t in range(end - 59, end + 1)]
        channels.append(dict(key=key, label=label, source=source, unit=unit,
                             value=values[-1], color=color, values=values))
    return {"mode": "SIMULATION", "synthetic": True, "hardware_connected": False,
            "station_status": "PREVIEW", "phase": None, "pump_pwm_pct": 0,
            "valve_energized": False, "capturing": False, "timestamp": end,
            "channels": channels, "history_seconds": 60,
            "message": "Tín hiệu minh họa giao diện; chưa kết nối phần cứng hoặc thu mẫu.",
            "capabilities": {"measurement": False, "hardware": False, "ai": False},
            "collection_protocol": {
                "version": collection_protocol({**SCORE_PHASE_DURATIONS, 'recovery_s': DEFAULT_RECOVERY_S}),
                "baseline_s": 60, "wait_exposure_s": 90, "exposure_s": 120, "recovery_s": DEFAULT_RECOVERY_S}}
