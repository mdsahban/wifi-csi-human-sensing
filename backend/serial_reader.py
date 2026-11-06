"""
=============================================================================
serial_reader.py - WiFi CSI Platform | Phase 1
=============================================================================
PURPOSE:
    This module is responsible for ONE job only:
    Connect to the ESP32 over a serial (COM) port and read every raw line
    that the ESP32 prints. It does NOT parse, process, or save anything.
    Separation of concerns - each module does exactly one thing.

HOW IT WORKS:
    The ESP32 firmware (csi_recv) uses UART to print CSI data.
    The CP2102 chip converts ESP32 UART signal into USB.
    pyserial opens that USB COM port and reads lines of text from it.

BAUD RATE:
    115200 bps is the standard baud rate used by ESP-IDF default UART config.
    Both sides (ESP32 and Python) must agree on this speed.

HOW TO VERIFY IT WORKS:
    Run this file directly: python serial_reader.py
    You should see raw CSI_DATA lines printed to the terminal.

HOW TO DEBUG:
    - If Port not found: Check Device Manager for correct COM port
    - If Permission denied: Close any other program using the COM port
    - If garbled text: Baud rate mismatch. Verify ESP32 UART is 115200
    - If only boot logs, no CSI_DATA: ESP32 needs a sender device
=============================================================================
"""

import serial
import serial.tools.list_ports
import threading
import time
import logging
import queue
from collections import deque

logger = logging.getLogger(__name__)

# Global queues that persist across Streamlit reruns
packet_queue = queue.Queue(maxsize=2000)
log_queue    = queue.Queue(maxsize=500)
log_messages = deque(maxlen=100)


def list_available_ports():
    """
    Scans the system for all available serial (COM) ports.
    Returns a list of dicts with port name and description.
    Used by the dashboard port selector dropdown.
    """
    ports = []
    for port in serial.tools.list_ports.comports():
        ports.append({
            'port': port.device,
            'description': port.description
        })
    return ports


class SerialReader:
    """
    Manages the serial connection to the ESP32.

    USAGE:
        reader = SerialReader(port='COM6', baud_rate=115200)
        reader.start(callback=my_function)
        ...
        reader.stop()
    """

    def __init__(self, port='COM6', baud_rate=115200, timeout=1):
        """
        port      - COM port where ESP32 is connected
        baud_rate - Speed of communication. Must match ESP32 firmware (115200)
        timeout   - Seconds to wait for a line before looping again
        """
        self.port      = port
        self.baud_rate = baud_rate
        self.timeout   = timeout
        self.serial    = None
        self.thread    = None
        self.running   = False
        self.callback  = None
        self.connected = False

        # Statistics for the dashboard
        self.packets_received = 0
        self.last_packet_time = None

    def connect(self):
        """
        Opens the serial port to the ESP32.
        Returns True if successful, False otherwise.
        """
        try:
            self.serial = serial.Serial(
                port     = self.port,
                baudrate = self.baud_rate,
                timeout  = self.timeout,
                bytesize = serial.EIGHTBITS,
                parity   = serial.PARITY_NONE,
                stopbits = serial.STOPBITS_ONE
            )
            if self.serial.is_open:
                self.connected = True
                logger.info(f"Connected to {self.port} at {self.baud_rate} baud")
                return True
            return False
        except serial.SerialException as e:
            logger.error(f"Serial connection failed: {e}")
            self.connected = False
            return False

    def disconnect(self):
        """Closes the serial port cleanly."""
        if self.serial and self.serial.is_open:
            self.serial.close()
        self.connected = False
        logger.info(f"Disconnected from {self.port}")

    def _read_loop(self):
        """
        Private background thread loop.
        Reads one complete line per iteration, decodes it, and calls callback.
        readline() blocks until newline is received OR timeout expires.
        """
        logger.info(f"Serial read loop started on {self.port}")
        while self.running:
            try:
                raw_bytes = self.serial.readline()
                if not raw_bytes:
                    continue

                # Decode bytes to string, replace bad bytes with ?
                line = raw_bytes.decode('utf-8', errors='replace').strip()

                if line:
                    self.packets_received += 1
                    self.last_packet_time = time.time()
                    if self.callback:
                        self.callback(line)

            except serial.SerialException as e:
                logger.error(f"Serial read error (USB disconnected?): {e}")
                self.connected = False
                self.running = False
                break
            except Exception as e:
                logger.warning(f"Unexpected error in read loop: {e}")

        logger.info("Serial read loop stopped")

    def start(self, callback):
        """
        Starts reading from the ESP32 in a background thread.
        callback - function that receives each raw line string
        Returns True if started, False otherwise.
        """
        if not self.connected:
            if not self.connect():
                return False

        self.callback = callback
        self.running  = True

        # daemon=True: thread is killed automatically when main program exits
        self.thread = threading.Thread(
            target = self._read_loop,
            name   = "SerialReaderThread",
            daemon = True
        )
        self.thread.start()
        logger.info("SerialReader started")
        return True

    def stop(self):
        """Stops the reading thread and closes the connection."""
        self.running = False
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=2)
        self.disconnect()
        logger.info("SerialReader stopped")

    def get_status(self):
        """Returns current connection status dict for the dashboard."""
        return {
            'connected':         self.connected,
            'port':              self.port,
            'baud_rate':         self.baud_rate,
            'packets_received':  self.packets_received,
            'last_packet_time':  self.last_packet_time
        }


# =============================================================================
# STANDALONE TEST
# Run: python serial_reader.py
# Expected output: Raw CSI_DATA lines printed to terminal
# =============================================================================
if __name__ == '__main__':
    import sys
    logging.basicConfig(
        level  = logging.INFO,
        format = '%(asctime)s [%(name)s] %(levelname)s: %(message)s'
    )

    print("=" * 60)
    print("  SerialReader - Standalone Test")
    print("=" * 60)

    print("\nAvailable COM Ports:")
    ports = list_available_ports()
    if not ports:
        print("  No COM ports found. Is the ESP32 plugged in?")
        sys.exit(1)
    for p in ports:
        print(f"  -> {p['port']}: {p['description']}")

    print("\nConnecting to COM6...")
    reader = SerialReader(port='COM6', baud_rate=115200)

    def print_line(line):
        print(f"  RAW: {line}")

    if reader.start(callback=print_line):
        print("Reading from ESP32. Press Ctrl+C to stop.\n")
        try:
            while True:
                time.sleep(1)
                s = reader.get_status()
                print(f"  [Status] Packets: {s['packets_received']}")
        except KeyboardInterrupt:
            print("\nStopping...")
    else:
        print("Could not connect. Check COM port.")

    reader.stop()
    print("Done.")
