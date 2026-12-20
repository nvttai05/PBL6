"""Pi 4 Bookworm driver using the installed lgpio C library and kernel line ownership."""
from ctypes import CDLL, c_int
import os
from pathlib import Path


def _checked(value):
    if value < 0:
        raise OSError(f'lgpio operation failed ({value})')
    return value


class GpioLed:
    def __init__(self, config):
        if os.geteuid() == 0:
            raise PermissionError('Run the Product service as its ordinary user')
        model = Path('/proc/device-tree/model').read_bytes()
        if not model.startswith(b'Raspberry Pi 4 Model B'):
            raise RuntimeError('LED driver requires Raspberry Pi 4 Model B')
        self.pin = config.bcm_pin
        self.off_level = int(not config.active_high)
        self.lib = CDLL('liblgpio.so.1')
        for name, count in (('lgGpiochipOpen', 1), ('lgGpiochipClose', 1),
                            ('lgGpioClaimOutput', 4), ('lgGpioWrite', 3)):
            function = getattr(self.lib, name)
            function.argtypes = [c_int] * count
            function.restype = c_int
        self.handle = _checked(self.lib.lgGpiochipOpen(0))
        try:
            _checked(self.lib.lgGpioClaimOutput(self.handle, 0, self.pin, self.off_level))
        except Exception:
            self.lib.lgGpiochipClose(self.handle)
            raise

    def write(self, on):
        level = 1 - self.off_level if on else self.off_level
        _checked(self.lib.lgGpioWrite(self.handle, self.pin, level))

    def close(self):
        _checked(self.lib.lgGpiochipClose(self.handle))
