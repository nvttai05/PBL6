"""Result indication. Only the worker thread accesses the driver."""
from dataclasses import dataclass
import logging
import threading
import time
from typing import Callable, Protocol


logger = logging.getLogger('robonose.product.result_led')
RESULT_TASKS = frozenset({'IDENTIFICATION', 'COFFEE'})


@dataclass(frozen=True)
class ResultLedConfig:
    enabled: bool = False
    bcm_pin: int = 17
    active_high: bool = True
    display_seconds: float = 5
    blink_hz: float = 2
    coffee_display_seconds: float = 3

    def __post_init__(self):
        if type(self.enabled) is not bool or type(self.active_high) is not bool:
            raise ValueError('result_led.enabled and active_high must be booleans')
        if type(self.bcm_pin) is not int or not 2 <= self.bcm_pin <= 27:
            raise ValueError('result_led.bcm_pin must be a BCM GPIO from 2 to 27')
        if type(self.display_seconds) not in (int, float) or not .1 <= self.display_seconds <= 30:
            raise ValueError('result_led.display_seconds must be in [.1, 30]')
        if type(self.coffee_display_seconds) not in (int, float) or not .1 <= self.coffee_display_seconds <= 30:
            raise ValueError('result_led.coffee_display_seconds must be in [.1, 30]')
        if type(self.blink_hz) not in (int, float) or not .1 <= self.blink_hz <= 10:
            raise ValueError('result_led.blink_hz must be in [.1, 10]')


class LedDriver(Protocol):
    def write(self, on: bool) -> None: ...
    def close(self) -> None: ...


def result_pattern(status, payload, synthetic, *, task='IDENTIFICATION'):
    """Map final verdicts to patterns for their own task."""
    if status != 'SUCCEEDED' or synthetic:
        return None
    decision = payload.get('decision')
    if task == 'COFFEE':
        return {'DETECTED': 'solid', 'NOT_DETECTED': 'blink'}.get(decision)
    if task != 'IDENTIFICATION':
        return None
    if decision == 'UNKNOWN':
        return 'blink'
    winner = payload.get('winner_person_id')
    if decision == 'MATCHED' and winner and any(
        ref.get('person_id') == winner for ref in payload.get('reference_snapshot', ())
    ):
        return 'solid'
    return None


@dataclass(frozen=True)
class Display:
    start: float
    duration: float
    half_period: float | None

    def at(self, now):
        deadline = self.start + self.duration
        if now >= deadline:
            return False, None
        if self.half_period is None:
            return True, deadline
        index = int(max(0, now - self.start) / self.half_period)
        boundary = self.start + (index + 1) * self.half_period
        return index % 2 == 0, min(deadline, boundary)


class ResultLed:
    def __init__(self, config: ResultLedConfig, driver: Callable[[], LedDriver], clock=time.monotonic):
        self.config = config
        self.clock = clock
        self.condition = threading.Condition()
        self.measurement_id = None
        self.task = None
        self.inference_id = None
        self.saved_sample = False
        self.finished = False
        self.display = None
        self.stopping = False
        self.worker = threading.Thread(target=self._run, args=(driver,), name='product-result-led', daemon=True)
        self.worker.start()

    def begin(self, measurement_id, *, hardware, task):
        with self.condition:
            self.task = task if hardware and task in RESULT_TASKS else None
            self.measurement_id = measurement_id if self.task else None
            self.inference_id = None
            self.saved_sample = False
            self.finished = False
            self.display = None
            self.condition.notify()

    def begin_saved_coffee(self, measurement_id, inference_id):
        with self.condition:
            if self.stopping:
                return
            self.task = 'COFFEE'
            self.measurement_id = measurement_id
            self.inference_id = inference_id
            self.saved_sample = True
            self.finished = False
            self.display = None
            self.condition.notify()

    def clear(self, measurement_id=None):
        with self.condition:
            if measurement_id is None or self.measurement_id == measurement_id:
                self.measurement_id = self.inference_id = self.display = self.task = None
                self.condition.notify()

    def bind(self, measurement_id, inference_id):
        with self.condition:
            if not self.stopping and self.measurement_id == measurement_id and self.inference_id is None:
                self.inference_id = inference_id

    def capture_for(self, inference_id):
        with self.condition:
            if (not self.stopping and not self.finished and self.measurement_id is not None
                    and self.inference_id == inference_id):
                return self.measurement_id, self.saved_sample
            return None

    def finish(self, measurement_id, inference_id, pattern):
        with self.condition:
            if (self.stopping or self.finished or self.measurement_id != measurement_id
                    or self.inference_id != inference_id):
                return
            self.finished = True
            self.display = None
            if pattern in ('solid', 'blink'):
                half_period = .5 / self.config.blink_hz if pattern == 'blink' else None
                duration = self.config.coffee_display_seconds if self.task == 'COFFEE' else self.config.display_seconds
                self.display = Display(self.clock(), duration, half_period)
            self.condition.notify()

    def close(self):
        with self.condition:
            self.stopping = True
            self.condition.notify()
        if self.worker.is_alive():
            self.worker.join(timeout=2)
            if self.worker.is_alive():
                logger.error('result_led worker did not stop before timeout')

    def _run(self, factory):
        driver = None
        try:
            driver = factory()
            driver.write(False)
            written = False
            while True:
                with self.condition:
                    if self.stopping:
                        break
                    now = self.clock()
                    target, wake = self.display.at(now) if self.display else (False, None)
                    if written == target:
                        self.condition.wait(None if wake is None else max(0, wake - now))
                        continue
                driver.write(target)
                written = target
        except Exception as error:
            logger.error('result_led driver failed: %s', type(error).__name__)
        finally:
            if driver is not None:
                try:
                    driver.write(False)
                except Exception as error:
                    logger.error('result_led could not switch off: %s', type(error).__name__)
                try:
                    driver.close()
                except Exception as error:
                    logger.error('result_led could not release GPIO: %s', type(error).__name__)


def create_result_led(settings):
    config = settings.result_led
    if not config.enabled or settings.mode != 'hardware' or not settings.hardware_enabled:
        return None
    from .gpio_led import GpioLed
    try:
        return ResultLed(config, lambda: GpioLed(config))
    except RuntimeError as error:
        logger.error('result_led could not start worker: %s', type(error).__name__)
        return None
