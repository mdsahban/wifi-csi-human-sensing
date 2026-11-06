# Low-Cost WiFi CSI-Based Human Sensing Platform

[![Python](https://img.shields.io/badge/Python-3.9%2B-blue.svg)](https://www.python.org/)
[![Hardware](https://img.shields.io/badge/Hardware-ESP32%20%7C%20ESP32--C6-red.svg)](https://espressif.com/)
[![Framework](https://img.shields.io/badge/UI-Streamlit-FF4B4B.svg)](https://streamlit.io/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

An end-to-end, low-cost platform for **device-free human presence detection and activity recognition** using Wi-Fi **Channel State Information (CSI)** collected from ESP32 microcontrollers.

---

## 📌 Table of Contents
- [Overview](#-overview)
- [System Architecture](#-system-architecture)
- [Key Features](#-key-features)
- [Hardware & Software Requirements](#-hardware--software-requirements)
- [Quick Start Guide](#-quick-start-guide)
  - [1. Clone Repository](#1-clone-repository)
  - [2. Install Python Dependencies](#2-install-python-dependencies)
  - [3. Flash ESP32 Firmware](#3-flash-esp32-firmware)
  - [4. Configure WiFi (No Recompile Needed!)](#4-configure-wifi-no-recompile-needed)
  - [5. Run the Live Dashboard](#5-run-the-live-dashboard)
- [OS-Specific Setup Instructions](#-os-specific-setup-instructions)
  - [Windows](#windows)
  - [macOS](#macos)
  - [Linux (Ubuntu / Debian)](#linux-ubuntu--debian)
- [Machine Learning Pipeline](#-machine-learning-pipeline)
  - [Recording Scenarios](#recording-scenarios)
  - [Training Custom Models](#training-custom-models)
- [Project Directory Structure](#-project-directory-structure)
- [Troubleshooting & FAQ](#-troubleshooting--faq)
- [Pushing to GitHub](#-pushing-to-github)
- [License](#-license)

---

## 🌟 Overview

Traditional human sensing relies on cameras (privacy-invasive) or wearable devices (cumbersome). Wi-Fi Channel State Information (CSI) measures fine-grained physical layer properties—such as amplitude and phase across orthogonal frequency-division multiplexing (OFDM) subcarriers—to sense indoor motion without wearables or visual surveillance.

This platform provides:
1. **ESP32 Firmware**: Efficiently captures subcarrier CSI frames from routine Wi-Fi router pings.
2. **Dynamic NVS Credential Flashing**: Change Wi-Fi networks in seconds without rebuilding firmware.
3. **Signal Processing Pipeline**: Hampel outlier filtering and moving average smoothing to eliminate commercial router AGC/MCS artifacts.
4. **Machine Learning Classifier**: Pre-trained Random Forest model for multi-class activity recognition (`empty_room`, `standing`, `walking`, `hand_movement`).
5. **Interactive Live Dashboard**: Real-time Streamlit web interface displaying amplitude waterfalls, RSSI, packet statistics, and predicted activities.

---

## 🏗 System Architecture

![Pipeline Architecture](docs/csi_pipeline_diagram.png)

```
[Wi-Fi Router / Hotspot]
          |
     (Wi-Fi Packets)
          v
   [ESP32 / ESP32-C6]  --- (UART / Serial) --->  [PC Serial Reader (pyserial)]
                                                              |
                                                              v
                                                    [Parser (parser.py)]
                                                              |
                                               +--------------+--------------+
                                               |                             |
                                               v                             v
                                     [Signal Processing]           [CSV Logger]
                                     - Hampel Filter                     |
                                     - Moving Average                    v
                                     - Feature Extraction           [datasets/]
                                               |
                                               v
                                     [Random Forest Model]
                                     (backend/csi_model.pkl)
                                               |
                                               v
                                   [Streamlit Live Dashboard]
                                     (http://localhost:8501)
```

---

## 🚀 Key Features

- **No Firmware Rebuilds for WiFi**: Store router or hotspot credentials directly into ESP32 NVS flash storage using `set_wifi.py`.
- **Pre-Compiled Binaries Included**: Flash your ESP32-C6 in seconds without downloading the 2GB+ ESP-IDF toolchain.
- **Hampel Spike Cleaning**: Removes sharp packet noise caused by automatic gain control (AGC) shifts.
- **Production-Grade Streamlit UI**: Dark mode dashboard displaying live subcarrier waterfall graphs, presence indicators, and activity logs.
- **Dataset Collection & Training Tools**: One-click scenario recording and streamlined scikit-learn model training.

---

## 🧰 Hardware & Software Requirements

### Hardware
- **ESP32 Board**: ESP32-C6 (recommended) or standard ESP32 (WROOM-32).
- **USB Cable**: Data-capable USB-C or Micro-USB cable.
- **Wi-Fi Network**: Any 2.4 GHz Wi-Fi router or smartphone mobile hotspot (WPA/WPA2/WPA3).

### Software
- **Python**: Version 3.9 or higher (3.10–3.12 recommended).
- **Operating System**: Windows 10/11, macOS, or Linux.

---

## ⚡ Quick Start Guide

### 1. Clone Repository
```bash
git clone https://github.com/<your-username>/wifi-csi-human-sensing.git
cd wifi-csi-human-sensing
```

### 2. Install Python Dependencies
Create a virtual environment and install the required packages:

**Windows (PowerShell / CMD):**
```powershell
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
```

**macOS / Linux:**
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

---

### 3. Flash ESP32 Firmware

Connect your ESP32 board to your computer via USB.

#### Option A: Quick Flash using Pre-compiled Binaries (Recommended)
You do not need to install ESP-IDF! Simply run:

**Windows:**
```powershell
firmware\flash_firmware.bat
```
*Or via command line:*
```powershell
python firmware/flash_firmware.py
```

**macOS / Linux:**
```bash
chmod +x firmware/flash_firmware.sh
./firmware/flash_firmware.sh
```

#### Option B: Build from Source using ESP-IDF (Advanced)
If you wish to modify the C firmware in `esp-csi`:
1. Install [ESP-IDF v5.4+](https://docs.espressif.com/projects/esp-idf/en/latest/esp32c6/get-started/).
2. Navigate to the firmware directory:
   ```bash
   cd esp-csi/examples/get-started/csi_recv_router
   idf.py set-target esp32c6
   idf.py build
   idf.py -p <PORT> flash
   cd ../../../..
   ```

---

### 4. Configure WiFi (No Recompile Needed!)

1. Copy the template configuration file:
   **Windows:**
   ```powershell
   copy wifi_config.json.example wifi_config.json
   ```
   **macOS / Linux:**
   ```bash
   cp wifi_config.json.example wifi_config.json
   ```

2. Open `wifi_config.json` in any text editor and fill in your network credentials:
   ```json
   {
       "ssid": "MyHomeWiFi",
       "password": "MySecretPassword",
       "port": "auto",
       "chip": "esp32c6"
   }
   ```
   *(Set `"port": "auto"` to automatically detect the COM port, or specify e.g. `"COM7"` / `"/dev/ttyUSB0"`).*

3. Write the credentials to the ESP32:
   **Windows:**
   ```powershell
   .\set_wifi.bat
   ```
   **macOS / Linux:**
   ```bash
   chmod +x set_wifi.sh
   ./set_wifi.sh
   ```

4. Press the **RESET (EN)** button on your ESP32 board. The LED will stabilize once connected to your Wi-Fi network.

---

### 5. Run the Live Dashboard

**Windows:**
Double-click `scripts\start_dashboard.bat` or run:
```powershell
python -m streamlit run dashboard/app.py
```

**macOS / Linux:**
```bash
chmod +x scripts/start_dashboard.sh
./scripts/start_dashboard.sh
```

Open your browser at **`http://localhost:8501`**. Select your serial port in the sidebar and click **Connect**.

---

## 💻 OS-Specific Setup Instructions

<details>
<summary><b>Windows 10 / 11 Setup Guide</b></summary>

1. **Install Python**: Download and install [Python 3.11+](https://www.python.org/downloads/). Ensure you check **"Add python.exe to PATH"** during installation.
2. **Install Drivers**: If your ESP32 COM port is not recognized, install:
   - [CP210x USB to UART Bridge VCP Drivers](https://www.silabs.com/developers/usb-to-uart-bridge-vcp-drivers) or
   - [CH340/CH341 Drivers](http://www.wch-ic.com/downloads/CH341SER_EXE.html)
3. **Execution Policy**: If PowerShell blocks script activation, run once as Administrator:
   ```powershell
   Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
   ```
4. **Run the Project**:
   ```powershell
   python -m venv venv
   .\venv\Scripts\activate
   pip install -r requirements.txt
   .\firmware\flash_firmware.bat
   .\set_wifi.bat
   .\scripts\start_dashboard.bat
   ```
</details>

<details>
<summary><b>macOS Setup Guide</b></summary>

1. **Install Prerequisites (Homebrew)**:
   ```bash
   brew install python git
   ```
2. **Serial Port Permissions**:
   Under macOS, serial devices typically appear under `/dev/cu.usbserial-*` or `/dev/cu.wchusbserial*`.
3. **Setup and Run**:
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ./firmware/flash_firmware.sh
   cp wifi_config.json.example wifi_config.json
   # Edit wifi_config.json with your credentials
   ./set_wifi.sh
   ./scripts/start_dashboard.sh
   ```
</details>

<details>
<summary><b>Linux (Ubuntu / Debian) Setup Guide</b></summary>

1. **Install Dependencies**:
   ```bash
   sudo apt update
   sudo apt install -y python3 python3-pip python3-venv git
   ```
2. **Dialout Group (Serial Permissions)**:
   Grant access to serial ports without needing sudo:
   ```bash
   sudo usermod -a -G dialout $USER
   ```
   *(Log out and log back in for changes to take effect).*
3. **Setup and Run**:
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ./firmware/flash_firmware.sh
   cp wifi_config.json.example wifi_config.json
   # Edit wifi_config.json with your credentials
   ./set_wifi.sh
   ./scripts/start_dashboard.sh
   ```
</details>

---

## 🔬 Machine Learning Pipeline

### Recording Scenarios
1. Open the Live Dashboard (`http://localhost:8501`).
2. In the left sidebar, locate **Data Logging**:
   - Select a scenario: `empty_room`, `standing`, `walking`, or `hand_movement`.
   - Click **Start Recording**.
   - Perform the activity for 1–2 minutes.
   - Click **Stop Recording**.
3. Datasets will automatically be saved into categorized CSV files under `datasets/<scenario>/`.

### Training Custom Models
To retrain the Random Forest model using newly gathered data:
```bash
python scripts/train_model.py
```
The script will:
- Ingest all CSV files in `datasets/`
- Apply the Hampel filter & sliding-window statistics (mean, variance, min, max, range, skewness, kurtosis)
- Evaluate model accuracy with a stratified train/test split
- Output classification metrics and save the retrained weights to `backend/csi_model.pkl`

---

## 📂 Project Directory Structure

```text
wifi-csi-human-sensing/
├── backend/                        # Backend processing & hardware interface
│   ├── __init__.py
│   ├── csi_model.pkl               # Trained Random Forest activity model
│   ├── logger.py                   # CSV dataset recorder
│   ├── parser.py                   # Raw UART CSI string parser & subcarrier extractor
│   ├── processing.py               # Hampel filter & feature computation
│   └── serial_reader.py            # Multithreaded serial reader
├── dashboard/                      # Web user interface
│   └── app.py                      # Real-time Streamlit dashboard
├── datasets/                       # Sample and recorded CSV datasets
│   ├── empty_room/                 # Static environment baseline
│   ├── hand_movement/              # Fine-grained motion
│   ├── standing/                   # Subtle human presence
│   └── walking/                    # Dynamic motion
├── docs/                           # Documentation assets
│   ├── csi_pipeline_diagram.png    # High-level architecture schematic
│   ├── workflow_animation.html     # Visual pipeline presentation
│   └── presentation_human_sensing_platform.pptx
├── esp-csi/                        # ESP-IDF firmware source code (Espressif CSI)
│   └── examples/get-started/csi_recv_router/
│       ├── main/app_main.c         # Modified firmware with NVS credential loader
│       └── sdkconfig.defaults      # Router receiver configuration
├── firmware/                       # Pre-compiled flashing utilities
│   ├── esp32c6/                    # Ready-to-flash binaries
│   │   ├── bootloader.bin
│   │   ├── csi_recv_router.bin
│   │   └── partition-table.bin
│   ├── flash_firmware.py           # Cross-platform flasher
│   ├── flash_firmware.bat          # Windows 1-click flasher
│   └── flash_firmware.sh           # Linux/macOS flasher
├── scripts/                        # Automation & training scripts
│   ├── start_dashboard.bat         # Windows dashboard launcher
│   ├── start_dashboard.sh          # Linux/macOS dashboard launcher
│   └── train_model.py              # ML model trainer
├── .gitattributes                  # Git line-ending normalization
├── .gitignore                      # Git exclusion rules
├── LICENSE                         # MIT License
├── README.md                       # Main project documentation
├── requirements.txt                # Python package dependencies
├── set_wifi.bat                    # Windows WiFi credential injector
├── set_wifi.py                     # Cross-platform NVS flash credential tool
├── set_wifi.sh                     # Linux/macOS WiFi credential injector
└── wifi_config.json.example        # Configuration template
```

---

## ❓ Troubleshooting & FAQ

### 1. Serial Port / COM Port "Access Denied" or "Resource Busy"
- **Cause**: Another application (like the dashboard, Arduino IDE, PuTTY, or another terminal) is holding the COM port open.
- **Solution**: Close any active Streamlit instances or terminal monitors before running `set_wifi` or flashing firmware.

### 2. No CSI Data Received / ESP32 Keeps Retrying Wi-Fi
- Verify that your router or phone hotspot is operating on **2.4 GHz** (standard ESP32 does not support 5 GHz Wi-Fi).
- Verify that SSID and password in `wifi_config.json` match exactly (case-sensitive).
- Re-run `set_wifi.py` and then press the **RESET** button on the ESP32.

### 3. ESP32 Flashing Times Out (`Failed to connect to ESP32`)
- Hold down the physical **BOOT** button on the ESP32 board while starting the flash script, then release it once flashing starts.

---

## 📤 Pushing to GitHub

Follow these steps to initialize and push this project to your GitHub account:

### Step 1: Install Git (if not already installed)
- **Windows**: Run `winget install --id Git.Git -e --source winget` or download from [git-scm.com](https://git-scm.com/).
- **macOS**: `brew install git`
- **Linux**: `sudo apt install git`

### Step 2: Initialize and Commit
Open terminal in the project root folder:
```bash
git init
git add .
git commit -m "Initial commit: WiFi CSI Human Sensing Platform"
```

### Step 3: Create a GitHub Repository and Push
1. Go to [GitHub.com](https://github.com) -> **New repository**.
2. Name your repository (e.g. `wifi-csi-human-sensing`) and leave "Initialize with README" unchecked.
3. Link your remote repository and push:
```bash
git branch -M main
git remote add origin https://github.com/<YOUR-USERNAME>/wifi-csi-human-sensing.git
git push -u origin main
```

---

## 📄 License
This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

