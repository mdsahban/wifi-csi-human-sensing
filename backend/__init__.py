"""
backend package - WiFi CSI Platform | Phase 1

Modules:
    serial_reader - Connects to ESP32 and reads raw serial data
    parser        - Parses raw CSI lines into structured dicts
    logger        - Saves parsed packets to CSV files
    processing    - Signal processing and human presence detection
"""
from . import serial_reader
from . import parser
from . import logger
from . import processing
