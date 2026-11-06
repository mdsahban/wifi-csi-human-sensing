"""
=============================================================================
parser.py - WiFi CSI Platform | Phase 1
=============================================================================
PURPOSE:
    Receives raw string lines from serial_reader.py and converts them into
    clean Python dictionaries. It also extracts the CSI subcarrier array
    and computes Amplitude and Phase for each subcarrier.

EXACT DATA FORMAT (from app_main.c, ESP32 target, line 184):
    Header line printed ONCE at startup:
        type,id,mac,rssi,rate,sig_mode,mcs,bandwidth,smoothing,
        not_sounding,aggregation,stbc,fec_coding,sgi,noise_floor,
        ampdu_cnt,channel,secondary_channel,local_timestamp,ant,
        sig_len,rx_format,len,first_word,data

    CSI Data lines printed FOR EVERY PACKET:
        CSI_DATA,<id>,<mac>,<rssi>,...,<len>,<first_word>,"[im0,re0,im1,re1,...]"

CSI BUFFER FORMAT:
    - Values are int8_t (signed 8-bit integers, range -128 to 127)
    - Stored in PAIRS: [imaginary_0, real_0, imaginary_1, real_1, ...]
    - For ESP32 WROOM-32 with HT40: up to 384 bytes (192 subcarriers)
    - LLTF (Long Training Field): first 128 bytes = 64 subcarriers

AMPLITUDE FORMULA:  sqrt(real^2 + imaginary^2)
PHASE FORMULA:      arctan2(imaginary, real)

HOW TO VERIFY:
    Run: python parser.py
    It will test parsing with a simulated CSI_DATA line.

HOW TO DEBUG:
    - If returns None: Line does not start with CSI_DATA (normal for boot logs)
    - If data array empty: The "[...]" bracket parsing failed
    - If amplitude all zeros: real and imaginary values are all zero (first_word invalid)
=============================================================================
"""

import re
import math
import time
import logging
from collections import deque

logger = logging.getLogger(__name__)

# Column names from the ESP32 firmware (ESP32 target, non-C5/C6 branch)
# Source: app_main.c line 184
# Column names from the ESP32 firmware (ESP32 target, non-C5/C6 branch)
# Source: app_main.c line 184
ESP32_COLUMNS = [
    'type',               # 0  - always "CSI_DATA"
    'id',                 # 1  - sequence number (monotonically increasing)
    'mac',                # 2  - sender MAC address (XX:XX:XX:XX:XX:XX)
    'rssi',               # 3  - Received Signal Strength in dBm (e.g., -45)
    'rate',               # 4  - PHY rate index
    'sig_mode',           # 5  - signal mode (0=non-HT, 1=HT)
    'mcs',                # 6  - MCS index (modulation and coding scheme)
    'bandwidth',          # 7  - bandwidth (0=HT20, 1=HT40)
    'smoothing',          # 8  - CSI smoothing flag
    'not_sounding',       # 9  - not sounding flag
    'aggregation',        # 10 - aggregation flag
    'stbc',               # 11 - Space Time Block Coding flag
    'fec_coding',         # 12 - FEC coding flag
    'sgi',                # 13 - Short Guard Interval flag
    'noise_floor',        # 14 - noise floor (dBm)
    'ampdu_cnt',          # 15 - AMPDU packet count
    'channel',            # 16 - WiFi channel number (e.g., 11)
    'secondary_channel',  # 17 - secondary channel (for HT40)
    'local_timestamp',    # 18 - ESP32 microsecond timestamp
    'ant',                # 19 - antenna index
    'sig_len',            # 20 - signal length
    'rx_format',          # 21 - receive format
    'len',                # 22 - length of CSI data buffer in bytes
    'first_word',         # 23 - first_word_invalid flag (0=valid, 1=invalid)
    'data'                # 24 - raw CSI buffer as string "[v0,v1,...,vN]"
]

# Column names for ESP32-C5 / ESP32-C6 firmware branch (14 metadata fields)
ESP32_C6_COLUMNS = [
    'type',               # 0  - always "CSI_DATA"
    'id',                 # 1  - sequence number
    'mac',                # 2  - sender MAC address
    'rssi',               # 3  - Received Signal Strength in dBm
    'rate',               # 4  - PHY rate index
    'noise_floor',        # 5  - noise floor (dBm)
    'fft_gain',           # 6  - FFT gain
    'agc_gain',           # 7  - AGC gain
    'channel',            # 8  - WiFi channel number
    'local_timestamp',    # 9  - timestamp (us)
    'sig_len',            # 10 - signal length
    'rx_state',           # 11 - receive state
    'len',                # 12 - length of CSI data buffer in bytes
    'first_word',         # 13 - first_word_invalid flag
    'data'                # 14 - raw CSI buffer
]


def parse_csi_line(raw_line):
    """
    Parses a single raw CSI_DATA line into a structured dictionary.

    This is the CORE function of the entire backend. Everything downstream
    (logging, processing, dashboard) depends on what this function produces.

    ARGS:
        raw_line (str): One raw line from serial_reader.py callback.
                        Example: 'CSI_DATA,42,1a:00:00:00:00:00,-52,...,"[4,-2,3,1,...]"'

    RETURNS:
        dict: Parsed packet data, or None if line is not a CSI_DATA line.

        The returned dict contains:
        - All metadata fields (id, mac, rssi, channel, timestamp, etc.)
        - 'csi_raw'      : list of int8 values [im0, re0, im1, re1, ...]
        - 'amplitude'    : list of float, one per subcarrier
        - 'phase'        : list of float (radians), one per subcarrier
        - 'num_subcarriers': int, number of valid subcarrier pairs
        - 'pc_timestamp' : float, Python time.time() when packet was received
    """
    # STEP 1: Filter out non-CSI lines
    # The ESP32 also prints boot logs, info messages, etc.
    # We only care about lines that start with "CSI_DATA"
    if not raw_line.startswith('CSI_DATA'):
        return None

    # STEP 2: Split the line into fields
    # The CSI data field at the end is wrapped in quotes and contains commas,
    # so we cannot simply split by comma.
    # We need to separate the data field from the metadata fields first.
    #
    # Strategy:
    # The data field is always the last field, formatted as: "[v0,v1,...,vN]"
    # We find the opening bracket '[' in the line to split there.

    try:
        # Find where the CSI data array starts - look for the quote+"[" pattern
        # The firmware prints: ,"[val0,val1,...]"\n
        bracket_start = raw_line.index('"[')
        bracket_end   = raw_line.rindex(']"')

        # STEP 3: Split metadata (before the bracket) and data (inside bracket)
        metadata_str = raw_line[:bracket_start]          # everything before "["
        data_str     = raw_line[bracket_start+2:bracket_end]  # inside the brackets

        # STEP 4: Parse metadata fields (comma separated)
        meta_fields = metadata_str.rstrip(',').split(',')

        # STEP 5: Build the result dictionary
        # Support both ESP32-C6 (14 meta fields) and legacy ESP32 (24 meta fields)
        if len(meta_fields) >= 24:
            columns = ESP32_COLUMNS[:-1]
        elif len(meta_fields) >= 14:
            columns = ESP32_C6_COLUMNS[:-1]
        else:
            logger.warning(f"Incomplete metadata: only {len(meta_fields)} fields found")
            return None

        packet = {}

        # Map each metadata field to its column name
        for i, col in enumerate(columns):
            if i < len(meta_fields):
                packet[col] = meta_fields[i].strip()

        # STEP 6: Convert numeric fields from string to proper types
        # int() converts strings like "-52" to the integer -52
        numeric_int_fields = [
            'id', 'rssi', 'rate', 'sig_mode', 'mcs', 'bandwidth',
            'smoothing', 'not_sounding', 'aggregation', 'stbc',
            'fec_coding', 'sgi', 'noise_floor', 'ampdu_cnt',
            'channel', 'secondary_channel', 'local_timestamp',
            'ant', 'sig_len', 'rx_format', 'rx_state', 'len',
            'first_word', 'fft_gain', 'agc_gain'
        ]
        for field in numeric_int_fields:
            if field in packet and packet[field]:
                try:
                    packet[field] = int(packet[field])
                except ValueError:
                    packet[field] = 0  # default if conversion fails

        # STEP 7: Parse the CSI data buffer
        # data_str looks like: "4,-2,3,1,-5,7,..."
        # Split by comma and convert each to int
        csi_raw = []
        for val in data_str.split(','):
            val = val.strip()
            if val:
                try:
                    csi_raw.append(int(val))
                except ValueError:
                    csi_raw.append(0)

        packet['csi_raw'] = csi_raw

        # STEP 8: Compute Amplitude and Phase
        # The CSI buffer has pairs: [imaginary_0, real_0, imaginary_1, real_1, ...]
        # We iterate in steps of 2 to get each (imaginary, real) pair
        amplitudes = []
        phases     = []

        for i in range(0, len(csi_raw) - 1, 2):
            imaginary = csi_raw[i]      # odd index: imaginary component
            real      = csi_raw[i + 1]  # even index: real component

            # Amplitude = magnitude of the complex number sqrt(re^2 + im^2)
            # This tells us the STRENGTH of the signal on this subcarrier
            amplitude = math.sqrt(real**2 + imaginary**2)
            amplitudes.append(amplitude)

            # Phase = angle of the complex number in radians
            # atan2 handles all quadrants correctly (avoids division by zero)
            # This tells us the DELAY of the signal on this subcarrier
            phase = math.atan2(imaginary, real)
            phases.append(phase)

        packet['amplitude']       = amplitudes
        packet['phase']           = phases
        packet['num_subcarriers'] = len(amplitudes)

        # Hardware timestamp from the ESP32 (microseconds since boot).
        # More accurate than Python time.time() for future FFT/DSP work.
        hw_ts = packet.get('local_timestamp', 0)
        packet['esp_timestamp_us'] = hw_ts
        packet['esp_timestamp_s']  = hw_ts / 1e6
        packet['pc_timestamp']     = time.time()

        return packet

    except (ValueError, IndexError) as e:
        logger.warning(f"Failed to parse CSI line: {e}")
        logger.debug(f"  Problematic line: {raw_line[:100]}...")
        return None


def get_mean_amplitude(packet):
    """
    Computes the mean amplitude across all subcarriers for a single packet.

    WHY: A single number (mean) is easier to plot and threshold than 64 values.
    For Phase 1, this gives us a good representative signal level per packet.

    ARGS:
        packet (dict): A parsed packet dict from parse_csi_line()

    RETURNS:
        float: Mean amplitude, or 0.0 if no amplitude data.
    """
    amps = packet.get('amplitude', [])
    if not amps:
        return 0.0
    return sum(amps) / len(amps)



class CSIPacketBuffer:
    """
    A sliding window buffer that holds the last N parsed CSI packets.

    WHY:
        The dashboard and processing module need access to RECENT packets
        (e.g., last 1 second) to compute variance and detect presence.
        We use a deque (double-ended queue) with a max length.
        When it's full, the oldest packet is automatically dropped.

    USAGE:
        buffer = CSIPacketBuffer(max_size=100)
        buffer.add(packet)
        recent_amplitudes = buffer.get_mean_amplitudes()
    """

    def __init__(self, max_size=200):
        """
        max_size (int): Maximum number of packets to keep.
                        At ~50 packets/sec, 200 = last 4 seconds.
        """
        self.max_size = max_size
        self._buffer  = deque(maxlen=max_size)

    def add(self, packet):
        """Adds a parsed packet to the buffer."""
        self._buffer.append(packet)

    def get_all(self):
        """Returns all packets in the buffer as a list."""
        return list(self._buffer)

    def get_mean_amplitudes(self):
        """
        Returns a list of mean amplitudes, one per packet in the buffer.
        This is what gets plotted on the live CSI graph in the dashboard.
        """
        return [get_mean_amplitude(p) for p in self._buffer]

    def get_rssi_values(self):
        """Returns a list of RSSI values from each packet in the buffer."""
        return [p.get('rssi', 0) for p in self._buffer]

    def __len__(self):
        return len(self._buffer)

    def clear(self):
        self._buffer.clear()


# =============================================================================
# STANDALONE TEST
# Run: python parser.py
# Tests parsing with a simulated CSI_DATA line
# =============================================================================
if __name__ == '__main__':
    logging.basicConfig(level=logging.DEBUG,
                        format='%(asctime)s [%(name)s] %(levelname)s: %(message)s')

    print("=" * 60)
    print("  Parser - Standalone Test")
    print("=" * 60)

    # Simulate a CSI_DATA line as the ESP32 would print it
    # Format confirmed from app_main.c source code
    test_line = (
        'CSI_DATA,42,1a:00:00:00:00:00,-52,11,1,7,1,1,0,0,0,0,0,-95,'
        '0,11,1,123456789,0,80,1,128,0,"[4,-2,3,1,-5,7,2,-3,6,-1,4,2,'
        '-3,5,1,-4,6,2,-2,4,3,-1,5,2,-3,4,1,-5,6,2,-2,4,3,-1,5,2,-3,'
        '4,1,-5,6,2,-2,4,3,-1,5,2,-3,4,1,-5,6,2,-2,4,3,-1,5,2,-3,4,1,'
        '-5,6,2,-2,4,3,-1,5,2,-3,4,1,-5,6,2,-2,4,3,-1,5,2,-3,4,1,-5,'
        '6,2,-2,4,3,-1,5,2,-3,4,1,-5,6,2,-2,4,3,-1,5,2,-3,4,1,-5,6,2]"'
    )

    print("\n[1] Testing parse_csi_line()...")
    packet = parse_csi_line(test_line)

    if packet:
        print(f"    type           : {packet['type']}")
        print(f"    id             : {packet['id']}")
        print(f"    mac            : {packet['mac']}")
        print(f"    rssi           : {packet['rssi']} dBm")
        print(f"    channel        : {packet['channel']}")
        print(f"    csi length     : {packet['len']} bytes")
        print(f"    num_subcarriers: {packet['num_subcarriers']}")
        print(f"    amplitude[0:5] : {[round(a, 2) for a in packet['amplitude'][:5]]}")
        print(f"    phase[0:5]     : {[round(p, 4) for p in packet['phase'][:5]]} radians")
        print(f"    mean amplitude : {round(get_mean_amplitude(packet), 4)}")
        print("    PASS")
    else:
        print("    FAIL - returned None")

    print("\n[2] Testing non-CSI line filter...")
    result = parse_csi_line("I (1234) wifi: mode:null")
    if result is None:
        print("    PASS - non-CSI line correctly returned None")
    else:
        print("    FAIL - non-CSI line should return None")

    print("\n[3] Testing CSIPacketBuffer...")
    buf = CSIPacketBuffer(max_size=5)
    for i in range(7):
        p = parse_csi_line(test_line)
        if p:
            p['id'] = i
            buf.add(p)
    print(f"    Added 7 packets to buffer of size 5")
    print(f"    Buffer length: {len(buf)} (should be 5)")
    amps = buf.get_mean_amplitudes()
    print(f"    Mean amplitudes: {[round(a, 2) for a in amps]}")
    print("    PASS" if len(buf) == 5 else "    FAIL")

    print("\nAll tests complete.")
