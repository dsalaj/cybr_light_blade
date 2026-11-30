"""Frame output to WLED, shared by blade_show.py and chain_show.py.

Two transports:
  UDP realtime (DRGB, port 21324) over Wi-Fi: Output(host, port)
  Adalight over the USB serial port:          Output(serial_port="/dev/cu.usbserial-0001")

Serial needs no Wi-Fi, so it keeps streaming when the board's Wi-Fi drops.
Opening the port restarts most ESP32 dev boards, so Output waits for WLED to
boot first. 115200 baud is WLED's default; 40 px at 50 fps uses about half of it.
Needs pyserial for serial (pip install pyserial, or it comes with esptool).
"""
import socket
import time


class Output:
    def __init__(self, host=None, port=21324, serial_port=None, baud=115200, boot_wait=4.0):
        self.ser = None
        if serial_port:
            import serial  # only needed for the serial transport
            s = serial.Serial()
            s.port, s.baudrate, s.timeout, s.write_timeout = serial_port, baud, 0, 1
            s.dtr = s.rts = False
            s.open()
            time.sleep(boot_wait)  # the board restarts when the port opens
            s.reset_input_buffer()
            self.ser = s
        else:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.dest = (host, port)

    def send(self, px, timeout=2):
        """px: list of [r, g, b]. timeout: seconds until WLED resumes its own effect (UDP only)."""
        data = bytes(v for p in px for v in p)
        try:
            if self.ser:
                n = len(px) - 1
                hi, lo = n >> 8, n & 0xFF
                self.ser.write(b"Ada" + bytes([hi, lo, hi ^ lo ^ 0x55]) + data)
                self.ser.reset_input_buffer()  # WLED may echo; nobody reads it
            else:
                self.sock.sendto(bytes([2, timeout]) + data, self.dest)
        except OSError:
            pass  # controller off, rebooting or USB dropout: keep going, resume when it's back
