#!/usr/bin/env python3
"""
=============================================================================
set_wifi.py  —  ESP32 WiFi Credential Flasher
=============================================================================

HOW TO USE:
  1. Open wifi_config.json and set your WiFi SSID and password
  2. Double-click set_wifi.bat  (or run: python set_wifi.py)
  3. Press the RESET button on the ESP32

That's it. No firmware rebuild needed — ever.

WHAT IT DOES:
  Writes your WiFi credentials into the ESP32's NVS flash partition.
  The firmware reads them on every boot. Supports routers, hotspots,
  office networks — any WPA/WPA2 network.

REQUIREMENTS:
  - ESP-IDF installed at D:\\Espressif  (detected automatically)
  - ESP32 plugged in via USB
  - Dashboard must be closed before running this script

WIFI_CONFIG.JSON FORMAT:
  {
      "ssid":     "YourWiFiName",
      "password": "YourPassword",
      "port":     "COM6"
  }
  Set "port" to "auto" to detect the ESP32 COM port automatically.
=============================================================================
"""

import os
import sys
import json
import serial.tools.list_ports
import subprocess
import tempfile

# ── Configuration ─────────────────────────────────────────────────────────────

SCRIPT_DIR    = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE   = os.path.join(SCRIPT_DIR, "wifi_config.json")

# NVS partition settings — must match firmware #define NVS_NAMESPACE in app_main.c
NVS_NAMESPACE      = "wifi_creds"
NVS_PARTITION_ADDR = "0x9000"
NVS_PARTITION_SIZE = 24576          # 24 KB

DEFAULT_BAUD = "921600"

# ── ESP-IDF Locations (checked in order) ─────────────────────────────────────

HOME_DIR = os.path.expanduser("~")
IDF_PATHS = [
    os.environ.get("IDF_PATH", ""),
    os.path.join(HOME_DIR, "esp", "esp-idf"),
    os.path.join(HOME_DIR, ".espressif"),
    "/opt/esp/idf",
    "/opt/esp-idf",
    r"D:\Espressif\frameworks",
    r"C:\Espressif\frameworks\esp-idf-v5.4.4",
    r"C:\Espressif\frameworks\esp-idf-v5.4",
    r"C:\Espressif\frameworks\esp-idf",
    r"C:\esp\esp-idf",
]

IDF_PYTHONS = [
    r"D:\Espressif\tools\python_env\idf5.4_py3.14_env\Scripts\python.exe",
    r"C:\Espressif\python_env\idf5.4_py3.11_env\Scripts\python.exe",
    r"C:\Espressif\python_env\idf5.4_py3.12_env\Scripts\python.exe",
    r"C:\Espressif\python_env\idf5.3_py3.11_env\Scripts\python.exe",
]

# ─────────────────────────────────────────────────────────────────────────────


def print_header():
    print()
    print("=" * 62)
    print("  ESP32 WiFi Credential Flasher")
    print("  Edit wifi_config.json — No rebuild needed")
    print("=" * 62)


def load_config():
    """Load wifi_config.json. Create a template if missing."""
    if not os.path.exists(CONFIG_FILE):
        template = {
            "ssid":     "YourWiFiName",
            "password": "YourPassword",
            "port":     "auto"
        }
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(template, f, indent=4)
        print(f"\n[!] wifi_config.json was missing — created a template at:")
        print(f"    {CONFIG_FILE}")
        print("    Edit it with your real WiFi details and run again.")
        return None

    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        try:
            cfg = json.load(f)
        except json.JSONDecodeError as e:
            print(f"\n[ERROR] wifi_config.json is invalid JSON: {e}")
            return None

    for key in ("ssid", "password", "port"):
        if key not in cfg:
            print(f"\n[ERROR] wifi_config.json is missing the '{key}' field.")
            return None

    ssid     = str(cfg["ssid"]).strip()
    password = str(cfg["password"]).strip()
    port     = str(cfg["port"]).strip()

    if ssid in ("YourWiFiName", ""):
        print("\n[!] wifi_config.json still has the placeholder SSID.")
        print("    Edit it with your real WiFi name and try again.")
        return None

    if len(ssid) > 32:
        print(f"\n[ERROR] SSID is too long ({len(ssid)} chars, max 32).")
        return None

    if len(password) > 63:
        print(f"\n[ERROR] Password is too long ({len(password)} chars, max 63).")
        return None

    chip = str(cfg.get("chip", "esp32c6")).strip()

    return {"ssid": ssid, "password": password, "port": port, "chip": chip}


def find_esp32_port(preferred_port):
    """Returns the COM port to use. Scans automatically if 'auto'."""
    if preferred_port.lower() != "auto":
        return preferred_port

    print("   Scanning for ESP32 USB-UART adapter...")
    esp_keywords = ["cp210", "ch340", "ch341", "ftdi", "esp32", "silabs", "prolific"]
    ports = list(serial.tools.list_ports.comports())

    matches = []
    for p in ports:
        desc = (p.description or "").lower()
        mfg  = (p.manufacturer or "").lower()
        if any(kw in desc or kw in mfg for kw in esp_keywords):
            matches.append(p.device)

    if not matches:
        all_ports = [p.device for p in ports]
        if all_ports:
            print(f"   No ESP32 adapter detected. Available: {', '.join(all_ports)}")
            print(f"   Set the correct port in wifi_config.json (e.g. COM6).")
        else:
            print("   No COM ports found. Is the ESP32 plugged in?")
        return None

    if len(matches) == 1:
        print(f"   Auto-detected ESP32 on {matches[0]}")
        return matches[0]

    print(f"   Multiple adapters found: {', '.join(matches)}. Using {matches[0]}.")
    return matches[0]


def find_idf_python():
    """Returns the path to ESP-IDF's bundled Python, or falls back to system Python."""
    for p in IDF_PYTHONS:
        if os.path.exists(p):
            return p
    return sys.executable


def find_nvs_gen():
    """Locates nvs_partition_gen command list, or None if not found."""
    # 1. Check if esp_idf_nvs_partition_gen package is available via Python
    for py in [find_idf_python(), sys.executable]:
        if py and os.path.exists(py):
            try:
                r = subprocess.run(
                    [py, "-m", "esp_idf_nvs_partition_gen", "--help"],
                    capture_output=True, text=True
                )
                if r.returncode == 0:
                    return [py, "-m", "esp_idf_nvs_partition_gen"]
            except Exception:
                pass

    # 2. Check ESP-IDF installation paths
    idf_env = os.environ.get("IDF_PATH", "")
    search  = ([idf_env] if idf_env else []) + IDF_PATHS
    py_bin  = find_idf_python()
    for base in search:
        if not base or not os.path.exists(base):
            continue
        candidate = os.path.join(
            base, "components", "nvs_flash",
            "nvs_partition_generator", "nvs_partition_gen.py"
        )
        if os.path.exists(candidate):
            return [py_bin, candidate]
        # Also check frameworks/esp-idf-* subdirectories
        try:
            for item in os.listdir(base):
                sub = os.path.join(base, item, "components", "nvs_flash",
                                   "nvs_partition_generator", "nvs_partition_gen.py")
                if os.path.exists(sub):
                    return [py_bin, sub]
        except Exception:
            pass
    return None


def find_esptool():
    """Returns an esptool command list, or None if not found."""
    for python in [find_idf_python(), sys.executable]:
        if python and os.path.exists(python):
            r = subprocess.run(
                [python, "-m", "esptool", "version"],
                capture_output=True, text=True
            )
            if r.returncode == 0:
                return [python, "-m", "esptool"]
    return None


def create_nvs_binary(ssid, password, output_path):
    """
    Generates a 24KB NVS binary using nvs_partition_gen.
    Namespace: wifi_creds  (matches firmware #define NVS_NAMESPACE in app_main.c)
    Keys:      ssid, password
    """
    nvs_cmd = find_nvs_gen()
    if not nvs_cmd:
        print("\n[ERROR] Cannot find nvs_partition_gen.")
        print("        Install it via: pip install esp-idf-nvs-partition-gen")
        print("        Or ensure ESP-IDF is installed (e.g. at D:\\Espressif or ~/esp/esp-idf).")
        return False

    csv_content = (
        "key,type,encoding,value\n"
        f"{NVS_NAMESPACE},namespace,,\n"
        f"ssid,data,string,{ssid}\n"
        f"password,data,string,{password}\n"
    )

    csv_path = output_path.replace(".bin", ".csv")
    with open(csv_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(csv_content)

    cmd = nvs_cmd + ["generate", csv_path, output_path, str(NVS_PARTITION_SIZE)]
    result = subprocess.run(cmd, capture_output=True, text=True)

    if os.path.exists(csv_path):
        os.unlink(csv_path)

    if result.returncode != 0:
        print(f"\n[ERROR] NVS binary generation failed:")
        print(result.stderr.strip() or result.stdout.strip())
        return False

    if not os.path.exists(output_path) or os.path.getsize(output_path) == 0:
        print("\n[ERROR] NVS binary was not created (empty file).")
        return False

    return True


def prompt_exit():
    if sys.stdin.isatty():
        try:
            input("\nPress Enter to exit...")
        except (EOFError, KeyboardInterrupt):
            pass


def flash_nvs(bin_path, port, esptool_cmd, chip="esp32c6"):
    """Flash only the NVS partition (0x9000) — firmware is NOT touched."""
    cmd = esptool_cmd + [
        "--chip",   chip,
        "--port",   port,
        "--baud",   "460800",
        "--before", "default_reset",
        "--after",  "hard_reset",
        "write_flash",
        NVS_PARTITION_ADDR,
        bin_path,
    ]
    print(f"   Flashing to {port} (chip: {chip})...")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(result.stdout[-2000:] if len(result.stdout) > 2000 else result.stdout)
        print(result.stderr[-1000:] if len(result.stderr) > 1000 else result.stderr)
    return result.returncode == 0


def main():
    print_header()

    # Step 1: Load config
    print("\n[1/4] Reading wifi_config.json...")
    cfg = load_config()
    if cfg is None:
        prompt_exit()
        sys.exit(1)

    ssid      = cfg["ssid"]
    password  = cfg["password"]
    port_pref = cfg["port"]
    chip      = cfg.get("chip", "esp32c6")

    print(f"       SSID     : {ssid}")
    print(f"       Password : {'*' * len(password)} ({len(password)} chars)")
    print(f"       Chip     : {chip}")

    # Step 2: Find COM port
    print("\n[2/4] Finding ESP32 COM port...")
    port = find_esp32_port(port_pref)
    if port is None:
        prompt_exit()
        sys.exit(1)
    print(f"       Port     : {port}")

    # Step 3: Find tools
    print("\n[3/4] Locating ESP-IDF tools...")
    esptool_cmd = find_esptool()
    if esptool_cmd is None:
        print("\n[ERROR] esptool not found. Run: pip install esptool")
        prompt_exit()
        sys.exit(1)

    nvs_gen_path = find_nvs_gen()
    if nvs_gen_path is None:
        print("\n[ERROR] nvs_partition_gen.py not found. Is ESP-IDF installed?")
        prompt_exit()
        sys.exit(1)

    print(f"       esptool  : OK")
    print(f"       nvs_gen  : OK")

    # Step 4: Build NVS binary + flash
    print("\n[4/4] Building NVS binary and flashing to ESP32...")
    bin_path = os.path.join(tempfile.gettempdir(), "nvs_wifi_creds.bin")

    if not create_nvs_binary(ssid, password, bin_path):
        prompt_exit()
        sys.exit(1)

    success = flash_nvs(bin_path, port, esptool_cmd, chip=chip)

    if os.path.exists(bin_path):
        os.unlink(bin_path)

    print()
    print("=" * 62)
    if success:
        print(f"  [SUCCESS] WiFi credentials stored!")
        print(f"  SSID: {ssid}")
        print()
        print(f"  Next step: Press RESET on the ESP32.")
        print(f"  It will now connect to [{ssid}].")
        print()
        print(f"  To switch networks later:")
        print(f"    1. Edit wifi_config.json")
        print(f"    2. Run set_wifi.bat again")
        print(f"    3. Press RESET on ESP32")
    else:
        print("  [FAILED] Could not flash credentials. Common causes:")
        print("  1. Dashboard is still running      -> close Streamlit first")
        print(f"  2. Wrong COM port (currently {port})")
        print(f"     -> set correct port in wifi_config.json")
        print("  3. ESP32 not detected              -> unplug and replug USB")
        print("  4. Hold BOOT button on ESP32 while the script starts")
    print("=" * 62)

    prompt_exit()


if __name__ == "__main__":
    main()
