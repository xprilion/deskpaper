"""
E-Paper 4.2" V2 driver for ESP32-S3 (SSD1683)
Adapted from Waveshare Pico driver for ESP32-S3 pin mapping.
"""

from machine import Pin, SPI
import utime

EPD_WIDTH = 400
EPD_HEIGHT = 300

# Pin mapping for ESP32-S3 (matching the Arduino demo wiring)
RST_PIN = 8
DC_PIN = 9
CS_PIN = 10
BUSY_PIN = 7
# SPI: SCK=GPIO12 (FSPICLK), MOSI=GPIO11 (FSPID)

LUT_ALL = [
    0x01, 0x0A, 0x1B, 0x0F, 0x03, 0x01, 0x01,
    0x05, 0x0A, 0x01, 0x0A, 0x01, 0x01, 0x01,
    0x05, 0x08, 0x03, 0x02, 0x04, 0x01, 0x01,
    0x01, 0x04, 0x04, 0x02, 0x00, 0x01, 0x01,
    0x01, 0x00, 0x00, 0x00, 0x00, 0x01, 0x01,
    0x01, 0x00, 0x00, 0x00, 0x00, 0x01, 0x01,
    0x01, 0x0A, 0x1B, 0x0F, 0x03, 0x01, 0x01,
    0x05, 0x4A, 0x01, 0x8A, 0x01, 0x01, 0x01,
    0x05, 0x48, 0x03, 0x82, 0x84, 0x01, 0x01,
    0x01, 0x84, 0x84, 0x82, 0x00, 0x01, 0x01,
    0x01, 0x00, 0x00, 0x00, 0x00, 0x01, 0x01,
    0x01, 0x00, 0x00, 0x00, 0x00, 0x01, 0x01,
    0x01, 0x0A, 0x1B, 0x8F, 0x03, 0x01, 0x01,
    0x05, 0x4A, 0x01, 0x8A, 0x01, 0x01, 0x01,
    0x05, 0x48, 0x83, 0x82, 0x04, 0x01, 0x01,
    0x01, 0x04, 0x04, 0x02, 0x00, 0x01, 0x01,
    0x01, 0x00, 0x00, 0x00, 0x00, 0x01, 0x01,
    0x01, 0x00, 0x00, 0x00, 0x00, 0x01, 0x01,
    0x01, 0x8A, 0x1B, 0x8F, 0x03, 0x01, 0x01,
    0x05, 0x4A, 0x01, 0x8A, 0x01, 0x01, 0x01,
    0x05, 0x48, 0x83, 0x02, 0x04, 0x01, 0x01,
    0x01, 0x04, 0x04, 0x02, 0x00, 0x01, 0x01,
    0x01, 0x00, 0x00, 0x00, 0x00, 0x01, 0x01,
    0x01, 0x00, 0x00, 0x00, 0x00, 0x01, 0x01,
    0x01, 0x8A, 0x9B, 0x8F, 0x03, 0x01, 0x01,
    0x05, 0x4A, 0x01, 0x8A, 0x01, 0x01, 0x01,
    0x05, 0x48, 0x03, 0x42, 0x04, 0x01, 0x01,
    0x01, 0x04, 0x04, 0x42, 0x00, 0x01, 0x01,
    0x01, 0x00, 0x00, 0x00, 0x00, 0x01, 0x01,
    0x01, 0x00, 0x00, 0x00, 0x00, 0x01, 0x01,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x02, 0x00, 0x00, 0x07, 0x17, 0x41, 0xA8,
    0x32, 0x30,
]


class EPD:
    def __init__(self):
        self.width = EPD_WIDTH
        self.height = EPD_HEIGHT
        self.reset_pin = Pin(RST_PIN, Pin.OUT)
        self.dc_pin = Pin(DC_PIN, Pin.OUT)
        self.cs_pin = Pin(CS_PIN, Pin.OUT)
        self.busy_pin = Pin(BUSY_PIN, Pin.IN, Pin.PULL_UP)

        # ESP32-S3 FSPI with explicit pin mapping
        self.spi = SPI(1, baudrate=4_000_000, polarity=0, phase=0,
                       sck=Pin(12), mosi=Pin(11))

    def _cmd(self, command):
        self.dc_pin.value(0)
        self.cs_pin.value(0)
        self.spi.write(bytearray([command]))
        self.cs_pin.value(1)

    def _data(self, data):
        self.dc_pin.value(1)
        self.cs_pin.value(0)
        self.spi.write(bytearray([data]))
        self.cs_pin.value(1)

    def _data_bulk(self, buf):
        self.dc_pin.value(1)
        self.cs_pin.value(0)
        self.spi.write(buf)
        self.cs_pin.value(1)

    def _wait_busy(self):
        while self.busy_pin.value() == 1:
            utime.sleep_ms(50)

    def reset(self):
        self.reset_pin.value(1)
        utime.sleep_ms(100)
        self.reset_pin.value(0)
        utime.sleep_ms(2)
        self.reset_pin.value(1)
        utime.sleep_ms(100)

    def init(self):
        """Initialize for normal (full refresh) B/W mode."""
        self.reset()
        self._wait_busy()

        self._cmd(0x12)  # SW Reset
        self._wait_busy()

        self._cmd(0x21)  # Display Update Control
        self._data(0x40)
        self._data(0x00)

        self._cmd(0x3C)  # Border Waveform
        self._data(0x05)

        self._cmd(0x11)  # Data Entry Mode
        self._data(0x03)  # X increment, Y increment

        self._cmd(0x44)  # RAM X address range
        self._data(0x00)
        self._data(0x31)  # 0x31 = 49 -> (49+1)*8 = 400 pixels

        self._cmd(0x45)  # RAM Y address range
        self._data(0x00)
        self._data(0x00)
        self._data(0x2B)  # 0x12B = 299
        self._data(0x01)

        self._cmd(0x4E)  # RAM X counter
        self._data(0x00)

        self._cmd(0x4F)  # RAM Y counter
        self._data(0x00)
        self._data(0x00)
        self._wait_busy()

    def clear(self):
        """Clear the display to white."""
        wide = self.width // 8
        white_row = bytearray([0xFF] * self.height)
        self._cmd(0x24)
        for _ in range(wide):
            self._data_bulk(white_row)
        self._cmd(0x26)
        for _ in range(wide):
            self._data_bulk(white_row)
        self._turn_on()

    def display(self, buf):
        """Display a raw 15000-byte 1-bit image buffer.

        buf: bytearray of length 15000 (400*300/8).
             Bit 1 = white, bit 0 = black. MSB first per byte.
             This matches Pillow's mode '1' tobytes() output.
        """
        self._cmd(0x24)
        self._data_bulk(buf)
        self._cmd(0x26)
        self._data_bulk(buf)
        self._turn_on()

    def display_fast(self, buf):
        """Display using fast refresh (~1.5s)."""
        self._cmd(0x24)
        self._data_bulk(buf)
        self._cmd(0x26)
        self._data_bulk(buf)
        self._cmd(0x22)
        self._data(0xC7)
        self._cmd(0x20)
        self._wait_busy()

    def _turn_on(self):
        self._cmd(0x22)
        self._data(0xF7)
        self._cmd(0x20)
        self._wait_busy()

    def sleep(self):
        """Enter deep sleep mode."""
        self._cmd(0x10)
        self._data(0x01)

    def init_fast(self):
        """Initialize for fast refresh mode (~1.5s)."""
        self.reset()
        self._wait_busy()
        self._cmd(0x12)
        self._wait_busy()

        self._cmd(0x21)
        self._data(0x40)
        self._data(0x00)

        self._cmd(0x3C)
        self._data(0x05)

        self._cmd(0x1A)
        self._data(0x6E)

        self._cmd(0x22)
        self._data(0x91)
        self._cmd(0x20)
        self._wait_busy()

        self._cmd(0x11)
        self._data(0x03)

        self._cmd(0x44)
        self._data(0x00)
        self._data(0x31)

        self._cmd(0x45)
        self._data(0x00)
        self._data(0x00)
        self._data(0x2B)
        self._data(0x01)

        self._cmd(0x4E)
        self._data(0x00)

        self._cmd(0x4F)
        self._data(0x00)
        self._data(0x00)
        self._wait_busy()
