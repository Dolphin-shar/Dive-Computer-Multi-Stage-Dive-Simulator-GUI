"""Waveshare 2.9" e-Paper V2 (SSD1680, 128x296) MicroPython driver.

Configured by default for the Waveshare ESP32 e-Paper Driver Board:
SCK=13, MOSI=14, MISO=12, CS=15, DC=27, RST=26, BUSY=25.
"""

import time
import framebuf
from machine import Pin, SPI

EPD_WIDTH = 128
EPD_HEIGHT = 296


class EPD_2in9:
    def __init__(
        self,
        spi=None,
        cs=15,
        dc=27,
        rst=26,
        busy=25,
        sck=13,
        mosi=14,
        miso=12,
    ):
        self.reset_pin = rst if isinstance(rst, Pin) else Pin(rst, Pin.OUT)
        self.dc_pin = dc if isinstance(dc, Pin) else Pin(dc, Pin.OUT)
        self.cs_pin = cs if isinstance(cs, Pin) else Pin(cs, Pin.OUT)
        self.busy_pin = busy if isinstance(busy, Pin) else Pin(busy, Pin.IN)

        if spi is None:
            self.spi = SPI(
                1,
                baudrate=4000000,
                polarity=0,
                phase=0,
                sck=Pin(sck),
                mosi=Pin(mosi),
                miso=Pin(miso),
            )
        else:
            self.spi = spi

        self.width = EPD_WIDTH
        self.height = EPD_HEIGHT

        self.buffer = bytearray(self.width * self.height // 8)
        self.fb = framebuf.FrameBuffer(
            self.buffer, self.width, self.height, framebuf.MONO_HLSB
        )

    def digital_write(self, pin, value):
        pin.value(value)

    def digital_read(self, pin):
        return pin.value()

    def delay_ms(self, delaytime):
        time.sleep_ms(delaytime)

    def spi_writebyte(self, data):
        self.spi.write(bytearray(data))

    def module_exit(self):
        self.digital_write(self.reset_pin, 0)

    def reset(self):
        self.digital_write(self.reset_pin, 1)
        self.delay_ms(20)
        self.digital_write(self.reset_pin, 0)
        self.delay_ms(2)
        self.digital_write(self.reset_pin, 1)
        self.delay_ms(20)

    def send_command(self, command):
        self.digital_write(self.dc_pin, 0)
        self.digital_write(self.cs_pin, 0)
        self.spi_writebyte([command])
        self.digital_write(self.cs_pin, 1)

    def send_data(self, data):
        self.digital_write(self.dc_pin, 1)
        self.digital_write(self.cs_pin, 0)
        if isinstance(data, int):
            self.spi_writebyte([data])
        else:
            self.spi.write(data)
        self.digital_write(self.cs_pin, 1)

    def ReadBusy(self):
        while self.digital_read(self.busy_pin) == 1:  # 0: idle, 1: busy
            self.delay_ms(10)

    def TurnOnDisplay(self):
        self.send_command(0x22)  # Display Update Control
        self.send_data(0xF7)
        self.send_command(0x20)  # Activate Display Update Sequence
        self.ReadBusy()

    def init(self):
        self.reset()
        self.ReadBusy()

        self.send_command(0x12)  # SWRESET
        self.ReadBusy()

        self.send_command(0x01)  # Driver output control
        self.send_data(0x27)
        self.send_data(0x01)
        self.send_data(0x00)

        self.send_command(0x11)  # Data entry mode
        self.send_data(0x03)

        # Set RAM X/Y address window
        self.send_command(0x44)
        self.send_data(0x00)
        self.send_data(self.width // 8 - 1)

        self.send_command(0x45)
        self.send_data(0x00)
        self.send_data(0x00)
        self.send_data((self.height - 1) & 0xFF)
        self.send_data(((self.height - 1) >> 8) & 0xFF)

        self.send_command(0x3C)  # BorderWaveform
        self.send_data(0x05)

        self.send_command(0x21)  # Display update control
        self.send_data(0x00)
        self.send_data(0x80)

        self.send_command(0x18)  # Read built-in temperature sensor
        self.send_data(0x80)

        self.SetCursor(0, 0)
        self.ReadBusy()

    def SetCursor(self, Xstart, Ystart):
        self.send_command(0x4E)  # SET_RAM_X_ADDRESS_COUNTER
        self.send_data(Xstart & 0xFF)

        self.send_command(0x4F)  # SET_RAM_Y_ADDRESS_COUNTER
        self.send_data(Ystart & 0xFF)
        self.send_data((Ystart >> 8) & 0xFF)

    def Clear(self, color=0xFF):
        self.SetCursor(0, 0)
        self.send_command(0x24)
        self.send_data(bytearray([color] * (self.width * self.height // 8)))
        self.TurnOnDisplay()

    def display(self):
        self.SetCursor(0, 0)
        self.send_command(0x24)
        self.send_data(self.buffer)
        self.TurnOnDisplay()

    def sleep(self):
        self.send_command(0x10)  # Enter deep sleep
        self.send_data(0x01)
        self.delay_ms(100)