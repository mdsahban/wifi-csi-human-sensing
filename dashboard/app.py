"""
=============================================================================
app.py - WiFi CSI Live Dashboard | Phase 1
=============================================================================
PURPOSE:
    A professional Streamlit web dashboard that shows real-time CSI data
    from the ESP32. Connects all backend modules together into one live UI.

FEATURES:
    - ESP32 connection status panel
    - Live CSI amplitude graph (last 100 packets)
    - RSSI chart
    - Human presence indicator with threshold logic
    - Packet counter and packet rate
    - CSV logging control (start/stop per scenario)
    - System log viewer
    - Dark themed, auto-refreshing UI

HOW TO RUN:
    streamlit run dashboard/app.py

HOW IT WORKS:
    Streamlit reruns the entire script every refresh cycle.
    We store shared state (reader, processor, buffer, logger) in
    st.session_state so they persist across reruns.
    The auto-refresh is triggered by st_autorefresh every 500ms.
=============================================================================
"""

import sys
import os
import time
import logging
import threading
import queue
from datetime import datetime
from collections import deque

import streamlit as st
import pandas as pd
import numpy as np

# ---------------------------------------------------------------------------
# PATH SETUP
# Add backend directory to Python path so we can import our modules
# ---------------------------------------------------------------------------
SCRIPT_DIR   = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
BACKEND_DIR  = os.path.join(PROJECT_ROOT, "backend")
sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, BACKEND_DIR)

from serial_reader import SerialReader, list_available_ports, packet_queue, log_queue, log_messages
from parser        import parse_csi_line, get_mean_amplitude, CSIPacketBuffer
from logger        import CSILogger, SCENARIOS
from processing    import SignalProcessor

# ---------------------------------------------------------------------------
# THREAD-SAFE DATA BRIDGE
# ---------------------------------------------------------------------------
# The SerialReader runs in a background thread.
# st.session_state can ONLY be accessed from the main Streamlit thread.
# Solution: We initialize these in st.session_state (below) and the callback
# references them.

# We define the callback here, but it will use the queues from session_state


class DashboardLogHandler(logging.Handler):
    def emit(self, record):
        msg = f"[{datetime.now().strftime('%H:%M:%S')}] {record.levelname}: {record.getMessage()}"
        log_messages.append(msg)

logging.basicConfig(level=logging.INFO)
dash_handler = DashboardLogHandler()
logging.getLogger().addHandler(dash_handler)

# ---------------------------------------------------------------------------
# PAGE CONFIGURATION
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title = "WiFi CSI Human Sensing Platform",
    page_icon  = "📡",
    layout     = "wide",
    initial_sidebar_state = "expanded"
)

# ---------------------------------------------------------------------------
# CUSTOM CSS — Dark theme with professional styling
# ---------------------------------------------------------------------------
st.markdown("""
<style>
    /* Main background */
    .stApp { background-color: #0d1117; color: #e6edf3; }

    /* Sidebar */
    [data-testid="stSidebar"] {
        background: linear-gradient(180deg, #161b22 0%, #0d1117 100%);
        border-right: 1px solid #30363d;
    }

    /* Metric cards */
    [data-testid="stMetric"] {
        background: #161b22;
        border: 1px solid #30363d;
        border-radius: 10px;
        padding: 12px;
    }
    [data-testid="stMetricLabel"]  { color: #8b949e !important; font-size: 12px; }
    [data-testid="stMetricValue"]  { color: #e6edf3 !important; font-size: 24px; font-weight: bold; }
    [data-testid="stMetricDelta"]  { color: #3fb950 !important; }

    /* Status badges */
    .status-online  { background:#1f6feb; color:white; padding:4px 12px;
                      border-radius:20px; font-size:13px; font-weight:600; }
    .status-offline { background:#6e7681; color:white; padding:4px 12px;
                      border-radius:20px; font-size:13px; }

    /* Presence indicator */
    .presence-human { background: linear-gradient(135deg, #da3633, #ff6b6b);
                      color:white; font-size:22px; font-weight:bold;
                      text-align:center; padding:20px; border-radius:12px;
                      border: 2px solid #ff6b6b; animation: pulse 1.5s infinite; }
    .presence-empty { background: linear-gradient(135deg, #1a7f37, #3fb950);
                      color:white; font-size:22px; font-weight:bold;
                      text-align:center; padding:20px; border-radius:12px;
                      border: 2px solid #3fb950; }

    @keyframes pulse {
        0%   { box-shadow: 0 0 0 0 rgba(218,54,51,0.6); }
        70%  { box-shadow: 0 0 0 12px rgba(218,54,51,0); }
        100% { box-shadow: 0 0 0 0 rgba(218,54,51,0); }
    }

    /* Section headers */
    .section-header {
        color: #58a6ff;
        font-size: 14px;
        font-weight: 600;
        letter-spacing: 1px;
        text-transform: uppercase;
        margin-bottom: 8px;
        border-bottom: 1px solid #21262d;
        padding-bottom: 4px;
    }

    /* Log box */
    .log-box {
        background: #0d1117;
        border: 1px solid #21262d;
        border-radius: 6px;
        padding: 10px;
        font-family: monospace;
        font-size: 11px;
        color: #8b949e;
        max-height: 200px;
        overflow-y: auto;
    }

    /* Hide streamlit branding */
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header {visibility: hidden;}
</style>
""", unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# AUTO-REFRESH
# Reruns the dashboard every 500ms to show live data
# streamlit-autorefresh must be installed: pip install streamlit-autorefresh
# ---------------------------------------------------------------------------
try:
    from streamlit_autorefresh import st_autorefresh
    st_autorefresh(interval=2000, key="autorefresh")
except ImportError:
    pass  # Auto-refresh optional; user can manually rerun

# ---------------------------------------------------------------------------
# SESSION STATE INITIALIZATION
# st.session_state persists data across Streamlit reruns
# ---------------------------------------------------------------------------
if 'reader'    not in st.session_state:
    st.session_state.reader     = None

if 'processor' not in st.session_state:
    st.session_state.processor  = SignalProcessor(window_size=100, threshold=100.0)

if 'buffer'    not in st.session_state:
    st.session_state.buffer     = CSIPacketBuffer(max_size=200)

if 'csi_logger' not in st.session_state:
    st.session_state.csi_logger = None

if 'packet_times' not in st.session_state:
    st.session_state.packet_times = deque(maxlen=50)

if 'latest_packet' not in st.session_state:
    st.session_state.latest_packet = None

if 'variance_history' not in st.session_state:
    st.session_state.variance_history = deque([0.0]*100, maxlen=100)

# ---------------------------------------------------------------------------
# PACKET CALLBACK — called by SerialReader background thread
# ---------------------------------------------------------------------------
def on_serial_line(raw_line):
    """
    This runs in the SerialReader BACKGROUND THREAD — NOT the Streamlit thread.
    RULE: Never touch st.session_state here. Only write to thread-safe Queues.
    The main Streamlit script drains these queues on every rerender.
    """
    # Put raw line into log queue (thread-safe)
    try:
        log_queue.put_nowait(raw_line)
    except queue.Full:
        pass  # Drop if queue is full — non-critical

    # Parse and put CSI packets into packet queue (thread-safe)
    packet = parse_csi_line(raw_line)
    if packet is not None:
        try:
            packet_queue.put_nowait(packet)
        except queue.Full:
            pass  # Drop oldest would require more code — just skip for now


# ---------------------------------------------------------------------------
# SIDEBAR — Connection Controls
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("## 📡 WiFi CSI Platform")
    st.markdown("**Phase 1** — Human Sensing")
    st.markdown("---")

    # --- Connection Panel ---
    st.markdown('<div class="section-header">🔌 Connection</div>',
                unsafe_allow_html=True)

    available_ports = list_available_ports()
    port_options    = [p['port'] for p in available_ports] or ['COM6']
    selected_port   = st.selectbox("COM Port", port_options,
                                   index=0 if 'COM6' in port_options else 0)

    baud_rate  = st.selectbox("Baud Rate", [921600, 115200, 9600], index=0)
    is_connected = (st.session_state.reader is not None and
                    st.session_state.reader.connected)

    col_a, col_b = st.columns(2)

    with col_a:
        if st.button("▶ Connect", use_container_width=True,
                     disabled=is_connected):
            reader = SerialReader(port=selected_port, baud_rate=baud_rate)
            if reader.start(callback=on_serial_line):
                st.session_state.reader    = reader
                st.session_state.processor.reset()
                st.session_state.buffer.clear()
                st.success(f"Connected to {selected_port}!")
            else:
                st.error("Connection failed. Check COM port.")

    with col_b:
        if st.button("⏹ Stop", use_container_width=True,
                     disabled=not is_connected):
            if st.session_state.reader:
                st.session_state.reader.stop()
                st.session_state.reader = None
                st.warning("Disconnected.")

    st.markdown("---")

    # --- Signal Processing Controls ---
    st.markdown('<div class="section-header">⚙️ Processing</div>',
                unsafe_allow_html=True)

    threshold = st.slider(
        "Presence Threshold (Variance)",
        min_value = 10.0,
        max_value = 1000.0,
        value     = 100.0,
        step      = 10.0,
        help      = "Variance above this value = Human Detected"
    )
    st.session_state.processor.set_threshold(threshold)

    smoothing = st.slider("Smoothing Window", 1, 20, 5,
                          help="Moving average window size")
    st.session_state.processor.smoothing_window = smoothing

    st.markdown("---")

    # --- CSV Logging Panel ---
    st.markdown('<div class="section-header">💾 CSV Logging</div>',
                unsafe_allow_html=True)

    scenario   = st.selectbox("Scenario", list(SCENARIOS.keys()))
    is_logging = (st.session_state.csi_logger is not None and
                  st.session_state.csi_logger.is_logging)

    if st.button("⏺ Start Recording", use_container_width=True,
                 disabled=is_logging):
        csi_logger = CSILogger(scenario=scenario)
        csi_logger.start()
        st.session_state.csi_logger = csi_logger
        st.success(f"Recording: {scenario}")

    if st.button("⏹ Stop Recording", use_container_width=True,
                 disabled=not is_logging):
        if st.session_state.csi_logger:
            st.session_state.csi_logger.stop()
            st.info("Recording stopped. CSV saved.")

    # CSV Download button
    if (st.session_state.csi_logger and
            st.session_state.csi_logger.filepath and
            os.path.exists(st.session_state.csi_logger.filepath)):
        with open(st.session_state.csi_logger.filepath, 'rb') as f:
            st.download_button(
                label         = "⬇ Download CSV",
                data          = f.read(),
                file_name     = os.path.basename(st.session_state.csi_logger.filepath),
                mime          = "text/csv",
                use_container_width = True
            )

# ---------------------------------------------------------------------------
# MAIN DASHBOARD — Header
# ---------------------------------------------------------------------------
st.markdown("# 📡 WiFi CSI Human Sensing Dashboard")
st.markdown("**Real-Time Channel State Information Monitoring** | ESP32-WROOM-32")

with st.expander("🌐 How it Works - Animated System Architecture", expanded=False):
    try:
        import streamlit.components.v1 as components
        html_path = os.path.join(PROJECT_ROOT, "docs", "workflow_animation.html")
        with open(html_path, "r", encoding="utf-8") as f:
            components.html(f.read(), height=650, scrolling=True)
    except Exception as e:
        st.error(f"Could not load animation: {e}")

# ---------------------------------------------------------------------------
# DRAIN QUEUES — Move data from background thread into session state
# ---------------------------------------------------------------------------
# This MUST run on every Streamlit rerun (every 2s).
# The background SerialReader thread cannot touch st.session_state directly,
# so it writes to packet_queue and log_queue. We drain them here in the
# main Streamlit thread where st.session_state is safe to access.

# 1. Drain log queue → append to log_messages deque for the System Logs panel
while not log_queue.empty():
    try:
        raw_line = log_queue.get_nowait()
        log_messages.append(f"[ESP32] {raw_line[:120]}")
    except queue.Empty:
        break

# 2. Drain packet queue → feed into processor, buffer, logger
packets_this_cycle = 0
while not packet_queue.empty():
    try:
        packet = packet_queue.get_nowait()
        mean_amp = get_mean_amplitude(packet)

        st.session_state.buffer.add(packet)
        st.session_state.processor.add(mean_amp)
        st.session_state.packet_times.append(time.time())
        st.session_state.latest_packet = packet
        packets_this_cycle += 1

        if (st.session_state.csi_logger and
                st.session_state.csi_logger.is_logging):
            st.session_state.csi_logger.write(packet)
    except queue.Empty:
        break



# ---------------------------------------------------------------------------
# STATUS ROW — 6 metric cards
# ---------------------------------------------------------------------------
reader_status = (st.session_state.reader.get_status()
                 if st.session_state.reader else
                 {'connected': False, 'port': '—', 'packets_received': 0,
                  'last_packet_time': None})

logger_status = (st.session_state.csi_logger.get_status()
                 if st.session_state.csi_logger else
                 {'is_logging': False, 'packets_written': 0})

# Compute packet rate (packets per second over last 5 seconds)
now = time.time()
recent_times = [t for t in st.session_state.packet_times
                if now - t < 5.0]
packet_rate = len(recent_times) / 5.0

col1, col2, col3, col4, col5, col6 = st.columns(6)

with col1:
    esp_status = "🟢 Online" if reader_status['connected'] else "🔴 Offline"
    st.metric("ESP32 Status", esp_status)

with col2:
    st.metric("COM Port", reader_status['port'])

with col3:
    st.metric("Packets Received", f"{reader_status['packets_received']:,}")

with col4:
    st.metric("Packet Rate", f"{packet_rate:.1f} pkt/s")

with col5:
    latest  = st.session_state.latest_packet
    rssi    = latest['rssi'] if latest else "—"
    st.metric("RSSI", f"{rssi} dBm" if isinstance(rssi, int) else rssi)

with col6:
    latest  = st.session_state.latest_packet
    channel = latest['channel'] if latest else "—"
    st.metric("Channel", f"CH {channel}" if isinstance(channel, int) else channel)

st.markdown("---")

# ---------------------------------------------------------------------------
# MAIN CONTENT — Two columns
# ---------------------------------------------------------------------------
left_col, right_col = st.columns([3, 1])

with left_col:
    # ---- Live CSI Amplitude Graph ----
    st.markdown("### 📈 Live CSI Amplitude")
    st.caption("Mean subcarrier amplitude over last 100 packets")

    results = st.session_state.processor.get_results()
    raw_amps = results['raw']
    smoothed = results['smoothed']

    if raw_amps:
        chart_data = pd.DataFrame({
            'Raw Amplitude':      raw_amps,
            'Smoothed (MA)':      smoothed
        })
        st.line_chart(chart_data, height=250, use_container_width=True)
    else:
        st.info("⏳ Waiting for CSI data from ESP32... Connect and ensure the sender is active.")
        # Show demo graph so the dashboard is not empty
        import math
        demo = [20 + 5 * math.sin(i * 0.3) for i in range(100)]
        st.line_chart(pd.DataFrame({'Demo (Empty Room)': demo}), height=250)

    # ---- RSSI Chart ----
    st.markdown("### 📶 RSSI Over Time")
    st.caption("Received Signal Strength Indicator (dBm)")

    rssi_vals = st.session_state.buffer.get_rssi_values()
    if rssi_vals:
        st.line_chart(pd.DataFrame({'RSSI (dBm)': rssi_vals}), height=150, use_container_width=True)
    else:
        demo_rssi = [-52 + (i % 5 - 2) for i in range(50)]
        st.line_chart(pd.DataFrame({'RSSI (dBm) Demo': demo_rssi}), height=150)

with right_col:
    # ---- Activity Recognition Indicator ----
    st.markdown("### 🏃 Activity Recognition")

    results  = st.session_state.processor.get_results()
    presence = results['presence']
    
    # If ML mode is active, display the specific activity
    if presence.get('ml_mode', False):
        label = presence['label']
        if label.lower() == 'empty room':
            st.markdown(
                f'<div class="presence-empty">🟢 {label.upper()}</div>',
                unsafe_allow_html=True
            )
        else:
            st.markdown(
                f'<div class="presence-human">🏃 {label.upper()} DETECTED</div>',
                unsafe_allow_html=True
            )
    else:
        # Fallback to Phase 1 variance logic
        if presence['presence']:
            st.markdown(
                f'<div class="presence-human">🔴 HUMAN DETECTED</div>',
                unsafe_allow_html=True
            )
        else:
            st.markdown(
                f'<div class="presence-empty">🟢 EMPTY ROOM</div>',
                unsafe_allow_html=True
            )

    st.markdown("<br>", unsafe_allow_html=True)

    # ---- Signal Statistics ----
    st.markdown("### 📊 Signal Stats")
    stats = results['stats']
    st.metric("Variance",  f"{stats['variance']:.1f}")
    st.metric("Threshold", f"{threshold:.1f}")
    st.metric("Mean Amp",  f"{stats['mean']:.2f}")
    st.metric("Std Dev",   f"{stats['std_dev']:.2f}")
    st.metric("Samples",   stats['count'])

    conf = presence['confidence']
    st.markdown(f"**Confidence:** {conf:.0%}")
    st.progress(conf)

st.markdown("---")

# ---------------------------------------------------------------------------
# BOTTOM ROW — Latest Packet + Logging Status + Heatmap
# ---------------------------------------------------------------------------
bot1, bot2, bot3 = st.columns([1, 1, 2])

with bot1:
    st.markdown("### 📦 Latest Packet")
    if latest := st.session_state.latest_packet:
        st.code(
            f"ID        : {latest.get('id', '—')}\n"
            f"MAC       : {latest.get('mac', '—')}\n"
            f"RSSI      : {latest.get('rssi', '—')} dBm\n"
            f"Channel   : {latest.get('channel', '—')}\n"
            f"Subcarriers: {latest.get('num_subcarriers', '—')}\n"
            f"CSI Len   : {latest.get('len', '—')} bytes\n"
            f"Timestamp : {latest.get('local_timestamp', '—')}",
            language="text"
        )
    else:
        st.info("No packets yet")

with bot2:
    st.markdown("### 💾 Logging Status")
    if logger_status['is_logging']:
        st.success(f"🔴 Recording: {scenario}")
        st.metric("Packets Logged", logger_status['packets_written'])
        if st.session_state.csi_logger:
            fp = st.session_state.csi_logger.filepath
            if fp:
                st.caption(f"📁 {os.path.basename(fp)}")
    else:
        st.info("⏹ Not Recording")
        st.caption("Select scenario and click 'Start Recording' in the sidebar")

with bot3:
    st.markdown("### 🌡️ CSI Amplitude Heatmap")
    st.caption("Subcarrier amplitudes across last 20 packets")

    packets = st.session_state.buffer.get_all()
    if len(packets) >= 5:
        # Build a matrix: rows=packets, cols=subcarriers
        MAX_SC = 64
        recent = packets[-20:]
        matrix = []
        for p in recent:
            amps = p.get('amplitude', [])
            row  = [amps[i] if i < len(amps) else 0.0
                    for i in range(MAX_SC)]
            matrix.append(row)

        df_heat = pd.DataFrame(matrix,
                               columns=[f'SC{i}' for i in range(MAX_SC)])
        st.dataframe(df_heat.style.background_gradient(cmap='RdYlGn', axis=None),
                     height=220, use_container_width=True)
    else:
        st.info("Need at least 5 packets for heatmap")

# ---------------------------------------------------------------------------
# SYSTEM LOG VIEWER
# ---------------------------------------------------------------------------
st.markdown("---")

log_col1, log_col2 = st.columns([6, 1])
with log_col1:
    st.markdown("### 🖥️ System Logs")
with log_col2:
    show_full = st.button("⛶ Fullscreen", use_container_width=True, key="log_fullscreen_btn")

@st.dialog("📋 System Logs — Full View", width="large")
def show_log_dialog(messages):
    lines = list(reversed(list(messages)))
    styled = []
    for line in lines:
        if "ERROR" in line or "FAIL" in line:
            styled.append(f"🔴 {line}")
        elif "WARN" in line:
            styled.append(f"🟡 {line}")
        elif "Connected" in line or "SUCCESS" in line or "started" in line:
            styled.append(f"🟢 {line}")
        elif "CSI" in line or "packet" in line.lower():
            styled.append(f"🔵 {line}")
        else:
            styled.append(f"⚪ {line}")
    st.code("\n".join(styled) if styled else "No log messages yet.", language="text")

if show_full and log_messages:
    show_log_dialog(log_messages)

if log_messages:
    lines = list(reversed(list(log_messages)))
    styled_lines = []
    for line in lines:
        if "ERROR" in line or "FAIL" in line:
            styled_lines.append(f"🔴 {line}")
        elif "WARN" in line:
            styled_lines.append(f"🟡 {line}")
        elif "Connected" in line or "SUCCESS" in line or "started" in line:
            styled_lines.append(f"🟢 {line}")
        elif "CSI" in line or "packet" in line.lower():
            styled_lines.append(f"🔵 {line}")
        else:
            styled_lines.append(f"⚪ {line}")
    st.code("\n".join(styled_lines), language="text", height=160)
else:
    st.caption("No log messages yet. Connect to ESP32 to see logs here.")

# ---------------------------------------------------------------------------
# FOOTER
# ---------------------------------------------------------------------------
st.markdown("---")
st.caption("WiFi CSI Human Sensing Platform | Phase 1 | ESP32-WROOM-32 | "
           "ESP-IDF v5.4.4 | Antigravity IDE")
