#!/usr/bin/env python3
"""
=============================================================================
flash_firmware.py - One-Click ESP32 Firmware Flasher
=============================================================================
Flashes pre-compiled WiFi CSI firmware binaries onto the ESP32.
No ESP-IDF installation required.
Works across Windows, macOS, and Linux.

Usage:
    python firmware/flash_firmware.py [--port COM_PORT] [--chip esp32c6]
=============================================================================
"""

import os
import sys
import argparse
import subprocess
import serial.tools.list_ports

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

def auto_detect_port():
    esp_keywords = ["cp210", "ch340", "ch341", "ftdi", "esp32", "silabs", "prolific", "usb to uart", "usb serial"]
    ports = list(serial.tools.list_ports.comports())
    matches = []
    for p in ports:
        desc = (p.description or "").lower()
        mfg = (p.manufacturer or "").lower()
        if any(kw in desc or kw in mfg for kw in esp_keywords):
            matches.append(p.device)
    if matches:
        return matches[0]
    if ports:
        return ports[0].device
    return None

def main():
    parser = argparse.ArgumentParser(description="Flash precompiled WiFi CSI firmware to ESP32")
    parser.add_argument("--chip", default="esp32c6", help="Target chip (default: esp32c6)")
    parser.add_argument("--port", default=None, help="Serial COM port (default: auto-detect)")
    parser.add_argument("--baud", default="460800", help="Baud rate for flashing (default: 460800)")
    args = parser.parse_args()

    port = args.port or auto_detect_port()
    if not port:
        print("[ERROR] No serial port detected. Please plug in your ESP32 board.")
        sys.exit(1)

    bin_dir = os.path.join(SCRIPT_DIR, args.chip)
    bootloader = os.path.join(bin_dir, "bootloader.bin")
    partition = os.path.join(bin_dir, "partition-table.bin")
    app = os.path.join(bin_dir, "csi_recv_router.bin")

    for f in [bootloader, partition, app]:
        if not os.path.exists(f):
            print(f"[ERROR] Firmware binary missing: {f}")
            sys.exit(1)

    print("=" * 60)
    print(f" Flashing WiFi CSI Firmware ({args.chip}) to {port}")
    print("=" * 60)

    cmd = [
        sys.executable, "-m", "esptool",
        "--chip", args.chip,
        "--port", port,
        "--baud", args.baud,
        "--before", "default_reset",
        "--after", "hard_reset",
        "write_flash",
        "--flash_mode", "dio",
        "--flash_size", "2MB",
        "--flash_freq", "80m",
        "0x0", bootloader,
        "0x8000", partition,
        "0x10000", app
    ]

    print("Running:", " ".join(cmd))
    res = subprocess.run(cmd)
    if res.returncode == 0:
        print("\n[SUCCESS] Firmware flashed successfully!")
        print("Next steps:")
        print("  1. Configure your WiFi in wifi_config.json")
        print("  2. Run set_wifi.py (or set_wifi.bat / ./set_wifi.sh) to store credentials")
        print("  3. Press the RESET button on your ESP32")
        print("  4. Start the dashboard via scripts/start_dashboard.bat or .sh")
    else:
        print("\n[FAILED] Flashing failed. If needed, hold down the BOOT button on the ESP32 while starting.")
        sys.exit(res.returncode)

if __name__ == "__main__":
    main()

