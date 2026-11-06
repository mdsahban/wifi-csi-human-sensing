"""
=============================================================================
logger.py - WiFi CSI Platform | Phase 1
=============================================================================
PURPOSE:
    Receives parsed CSI packet dictionaries from parser.py and saves them
    to CSV (Comma Separated Values) files on disk. Each scenario (empty room,
    walking, standing, hand movement) gets its own subfolder and timestamped
    CSV file.

WHY CSV:
    - Human readable - you can open it in Excel or any text editor
    - pandas (our data science library) reads CSV natively
    - Easy to version control and share
    - Future ML phases (Phase 4) will load CSV datasets for training

FOLDER STRUCTURE CREATED:
    datasets/
    |-- empty_room/
    |   |-- 2026-08-02_14-30-00_empty_room.csv
    |   |-- 2026-08-02_15-00-00_empty_room.csv
    |-- walking/
    |   |-- 2026-08-02_14-35-00_walking.csv
    |-- standing/
    |-- hand_movement/

CSV COLUMN LAYOUT:
    pc_timestamp, id, mac, rssi, noise_floor, channel, bandwidth,
    local_timestamp, len, num_subcarriers, mean_amplitude,
    amplitude_variance, amp_0, amp_1, ..., amp_63

HOW TO VERIFY:
    Run: python logger.py
    Check that a CSV file is created in datasets/empty_room/

HOW TO DEBUG:
    - If PermissionError: file is open in Excel. Close it.
    - If path does not exist: run from project root directory
=============================================================================
"""

import csv
import os
import time
import logging
import threading
from datetime import datetime

logger = logging.getLogger(__name__)

# Dataset scenario labels - matches the folder names in datasets/
SCENARIOS = {
    'empty_room':    'datasets/empty_room',
    'walking':       'datasets/walking',
    'standing':      'datasets/standing',
    'hand_movement': 'datasets/hand_movement'
}

# How many subcarrier amplitude values to store per packet
# For ESP32 WROOM-32 with LLTF only: 64 subcarriers
MAX_SUBCARRIERS = 64


class CSILogger:
    """
    Manages CSV file creation and packet logging for a given scenario.

    USAGE:
        log = CSILogger(scenario='empty_room', base_path='../datasets')
        log.start()
        log.write(packet)   # call this for every parsed packet
        log.stop()
        print(log.get_filepath())
    """

    def __init__(self, scenario='empty_room', base_path='datasets',
                 max_subcarriers=MAX_SUBCARRIERS):
        """
        scenario        - which scenario we are recording (e.g., 'walking')
        base_path       - root path of the datasets directory
        max_subcarriers - how many subcarrier columns to include in CSV
        """
        if scenario not in SCENARIOS:
            raise ValueError(f"Invalid scenario '{scenario}'. "
                             f"Choose from: {list(SCENARIOS.keys())}")

        self.scenario        = scenario
        self.max_subcarriers = max_subcarriers
        self.filepath        = None   # will be set when start() is called
        self.file_handle     = None   # open file object
        self.writer          = None   # csv.DictWriter object
        self.is_logging      = False  # flag for the dashboard status indicator
        self.packets_written = 0      # count of rows written to file
        self._lock           = threading.Lock()  # thread safety for concurrent writes

        # Build the absolute path to the scenario folder
        script_dir  = os.path.dirname(os.path.abspath(__file__))
        project_dir = os.path.dirname(script_dir)  # go up from backend/ to root
        self.folder = os.path.join(project_dir, base_path,
                                   os.path.basename(SCENARIOS[scenario]))

    def _build_csv_headers(self):
        """
        Builds the list of CSV column names.

        WHY DYNAMIC HEADERS:
            We store amplitude for each subcarrier as a separate column.
            This makes it easy to load into pandas and train ML models later.
            Instead of 'amplitude' = [1.2, 3.4, ...], we get:
            'amp_0', 'amp_1', 'amp_2', ... 'amp_63'
        """
        # Metadata columns
        headers = [
            'pc_timestamp',       # Unix timestamp from Python (seconds)
            'pc_datetime',        # Human readable datetime string
            'packet_id',          # ESP32 sequence number
            'mac',                # sender MAC address
            'rssi',               # signal strength in dBm
            'noise_floor',        # noise floor in dBm
            'channel',            # WiFi channel
            'bandwidth',          # 0=HT20, 1=HT40
            'local_timestamp',    # ESP32 microsecond timestamp
            'len',                # CSI buffer length in bytes
            'num_subcarriers',    # number of amplitude/phase pairs extracted
            'mean_amplitude',     # average amplitude across all subcarriers
            'amplitude_variance', # variance of amplitude (used for threshold)
            'scenario'            # label for ML training later
        ]

        # Add one column for each subcarrier amplitude
        for i in range(self.max_subcarriers):
            headers.append(f'amp_{i}')

        return headers

    def start(self):
        """
        Creates the output CSV file and writes the header row.
        Call this ONCE before starting to write packets.

        RETURNS: str - the full filepath of the created CSV file.
        """
        # Ensure the folder exists (create it if not)
        os.makedirs(self.folder, exist_ok=True)

        # Generate a timestamped filename so each session gets a unique file
        # e.g., "2026-08-02_14-30-00_empty_room.csv"
        timestamp = datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
        filename  = f"{timestamp}_{self.scenario}.csv"
        self.filepath = os.path.join(self.folder, filename)

        # Open the file for writing
        # newline='' is required for csv.writer on Windows to prevent
        # adding extra blank lines between rows
        self.file_handle = open(self.filepath, 'w', newline='', encoding='utf-8')

        # DictWriter allows us to write dictionaries directly as rows
        # extrasaction='ignore' means: if the dict has extra keys, ignore them
        headers = self._build_csv_headers()
        self.writer = csv.DictWriter(
            self.file_handle,
            fieldnames    = headers,
            extrasaction  = 'ignore'
        )
        self.writer.writeheader()

        self.is_logging      = True
        self.packets_written = 0

        logger.info(f"Started logging to: {self.filepath}")
        return self.filepath

    def write(self, packet):
        """
        Writes a single parsed packet dictionary as one CSV row.

        ARGS:
            packet (dict): Output from parser.parse_csi_line()

        THREAD SAFETY:
            Uses a lock because the serial reader callback runs in a
            background thread while the dashboard main thread might also
            read the packet count simultaneously.
        """
        if not self.is_logging or self.writer is None:
            return

        try:
            amplitudes = packet.get('amplitude', [])
            mean_amp   = sum(amplitudes) / len(amplitudes) if amplitudes else 0.0

            # Compute amplitude variance
            # Variance = mean of squared deviations from the mean
            # High variance = rapid signal changes = human movement detected
            if len(amplitudes) > 1:
                variance = sum((a - mean_amp)**2 for a in amplitudes) / len(amplitudes)
            else:
                variance = 0.0

            # Build the row dictionary
            row = {
                'pc_timestamp':       packet.get('pc_timestamp', time.time()),
                'pc_datetime':        datetime.fromtimestamp(
                                        packet.get('pc_timestamp', time.time())
                                      ).strftime('%Y-%m-%d %H:%M:%S.%f'),
                'packet_id':          packet.get('id', 0),
                'mac':                packet.get('mac', ''),
                'rssi':               packet.get('rssi', 0),
                'noise_floor':        packet.get('noise_floor', 0),
                'channel':            packet.get('channel', 0),
                'bandwidth':          packet.get('bandwidth', 0),
                'local_timestamp':    packet.get('local_timestamp', 0),
                'len':                packet.get('len', 0),
                'num_subcarriers':    packet.get('num_subcarriers', 0),
                'mean_amplitude':     round(mean_amp, 4),
                'amplitude_variance': round(variance, 4),
                'scenario':           self.scenario
            }

            # Add individual subcarrier amplitudes (amp_0 to amp_63)
            for i in range(self.max_subcarriers):
                row[f'amp_{i}'] = round(amplitudes[i], 4) if i < len(amplitudes) else 0.0

            # Write the row under the lock (thread-safe)
            with self._lock:
                self.writer.writerow(row)
                self.file_handle.flush()  # write to disk immediately
                self.packets_written += 1

        except Exception as e:
            logger.error(f"Error writing packet to CSV: {e}")

    def stop(self):
        """
        Flushes and closes the CSV file cleanly.
        Always call this when done recording.
        """
        if self.file_handle:
            self.file_handle.flush()
            self.file_handle.close()
            self.file_handle = None
            self.writer       = None

        self.is_logging = False
        logger.info(f"Stopped logging. Total packets written: {self.packets_written}")
        logger.info(f"File saved: {self.filepath}")

    def get_status(self):
        """Returns current logging status dict for the dashboard."""
        return {
            'is_logging':      self.is_logging,
            'scenario':        self.scenario,
            'filepath':        self.filepath,
            'packets_written': self.packets_written
        }

    def get_filepath(self):
        """Returns the path of the current CSV file."""
        return self.filepath


# =============================================================================
# STANDALONE TEST
# Run: python logger.py
# Expected: Creates a test CSV file in datasets/empty_room/
# =============================================================================
if __name__ == '__main__':
    import sys
    logging.basicConfig(level=logging.INFO,
                        format='%(asctime)s [%(name)s] %(levelname)s: %(message)s')

    print("=" * 60)
    print("  CSILogger - Standalone Test")
    print("=" * 60)

    # Add parent directory to path so we can import parser
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

    # Create a test logger for 'empty_room'
    print("\n[1] Creating CSILogger for 'empty_room'...")
    csi_logger = CSILogger(scenario='empty_room')
    filepath   = csi_logger.start()
    print(f"    CSV file created: {filepath}")

    # Simulate a fake packet (as if parser.py returned it)
    print("\n[2] Writing 5 test packets...")
    import math
    import random
    for i in range(5):
        fake_amplitudes = [random.uniform(3.0, 6.0) for _ in range(64)]
        fake_packet = {
            'pc_timestamp':   time.time(),
            'id':             i,
            'mac':            '1a:00:00:00:00:00',
            'rssi':           -52,
            'noise_floor':    -95,
            'channel':        11,
            'bandwidth':      1,
            'local_timestamp': 1000000 + i * 20000,
            'len':            128,
            'num_subcarriers': 64,
            'amplitude':      fake_amplitudes
        }
        csi_logger.write(fake_packet)
        print(f"    Written packet {i+1}")

    csi_logger.stop()
    print(f"\n    Status: {csi_logger.get_status()}")

    # Verify the file exists and has content
    print("\n[3] Verifying CSV file...")
    if os.path.exists(filepath):
        with open(filepath, 'r') as f:
            lines = f.readlines()
        print(f"    File exists: YES")
        print(f"    Total rows (incl. header): {len(lines)}")
        print(f"    Header: {lines[0][:80]}...")
        print(f"    First data row: {lines[1][:80]}...")
        print("    PASS" if len(lines) == 6 else "    FAIL - expected 6 rows (1 header + 5 data)")
    else:
        print("    FAIL - file not found!")

    print("\nLogger test complete.")
