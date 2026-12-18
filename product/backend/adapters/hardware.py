from collections import deque
import threading
import time

from robonose_s3.clock import Clock
from robonose_s3.config import Config
from robonose_s3.session import Session


class SimulationClock(Clock):
    def __init__(self, speed=1):
        super().__init__()
        self.speed = speed

    def now(self):
        return super().now() * self.speed


class HardwareAdapter:
    """Single Session/Recorder owner, no HTTP calls to development dashboard."""
    def __init__(self, settings):
        self.settings = settings
        self.session = None
        self.transport = None
        self.messages = deque(maxlen=256)
        self.command_lock = threading.RLock()
        self.injected_error = None

    def open(self, durations):
        if self.session and not self.session.finished.is_set():
            return
        clock = SimulationClock(self.settings.simulation_speed) if self.settings.mode == 'simulation' else Clock()
        config = Config(baseline_s=durations['baseline_s'], exposure_s=durations['exposure_s'],
                        recovery_s=durations['recovery_s'], checkpoint_s=.5)
        root = self.settings.data_root / self.settings.mode
        kwargs = {}
        mode = 'SIMULATED'
        if self.settings.mode != 'simulation':
            from robonose_s3.hardware import HardwareEngine
            from robonose_s3.usb_protocol import SerialOptions
            if self.settings.mode == 'emulation':
                from robonose_s3.emulator import EmulatedTransport
                self.transport = EmulatedTransport(clock, 257)
                options = SerialOptions('EMULATED', 'emulated', ack_timeout_s=.2, off_timeout_s=.5)
                factory = lambda: self.transport
                mode = 'EMULATED'
            else:
                if not self.settings.hardware_enabled:
                    raise RuntimeError('Hardware is not enabled')
                options = SerialOptions(self.settings.serial_port, self.settings.serial_kind)
                factory = None
                mode = 'HARDWARE'
            kwargs['engine_factory'] = lambda cfg, clk, rec: HardwareEngine(cfg, clk, rec, options, factory,
                allow_pwm=self.settings.mode=='hardware')
        self.injected_error = None
        self.session = Session(root, config=config, clock=clock, mode=mode,
            io_hook=self._io_hook, on_message=self.messages.append, **kwargs)
        self.session.start()
        self.wait(lambda s: s.get('phase') == 'MONITOR', timeout=16)
        # Firmware owns timed phase deadlines; CONFIG requires confirmed MONITOR.
        if self.settings.mode != 'simulation':
            self.command('configure '+','.join(str(durations[k]) for k in ('baseline_s','exposure_s','recovery_s')), 'MONITOR')

    def _io_hook(self, _):
        if self.injected_error:
            raise OSError(self.injected_error)

    def post_pwm(self, pct, identifier):
        return self.settings.mode=='hardware' and self.session and self.session.post(f'set_pwm {pct}',identifier)

    def snapshot(self):
        return self.session.snapshot() if self.session else None

    def wait(self, predicate, timeout=None):
        deadline = time.monotonic() + (timeout or self.settings.command_timeout_s)
        while time.monotonic() < deadline:
            snapshot = self.snapshot()
            if snapshot and predicate(snapshot):
                return snapshot
            if self.session and (self.session.finished.is_set() or snapshot.get('phase') == 'ERROR'):
                raise RuntimeError(snapshot.get('fault') or snapshot.get('writer', {}).get('error') or 'Device session stopped')
            time.sleep(.01)
        raise TimeoutError('Command/ACK deadline exceeded')

    def command(self, text, expected):
        with self.command_lock:
            if not self.session or not self.session.post(text):
                raise RuntimeError('Device command queue unavailable')
            def applied(snapshot):
                return (self.session.commands.unfinished_tasks == 0
                    and getattr(self.session.engine, 'pending', None) is None
                    and snapshot['phase'] == expected)
            result = self.wait(applied)
            if self.messages and str(self.messages[-1]).startswith('REJECTED'):
                raise RuntimeError(str(self.messages[-1]))
            return result

    def close(self, reason='product session ended'):
        if self.session:
            self.session.request_stop(reason)
            if not self.session.finished.wait(16):
                raise TimeoutError('Device shutdown not confirmed')
            return self.snapshot()
        return None

    def simulate_fault(self):
        if self.settings.mode == 'hardware':
            raise ValueError('Fault injection is unavailable in hardware mode')
        if self.settings.mode == 'emulation':
            self.transport.samples_enabled = False
        else:
            self.injected_error = 'SIMULATED device/storage fault'
