# Pico 2W Bluetooth Mouse Relay

This project transforms a Raspberry Pi Pico 2W into a BLE HID relay (combined keyboard + mouse) that advertises as **Apple Wireless Keyboard** and is controlled from a Mac via USB serial.

## Project Overview

The system consists of two parts:
1.  **Firmware (C SDK + BTstack)**: Runs on the Pico 2W. It acts as a BLE HID device and a USB-to-BLE relay.
2.  **Controller (Python)**: Runs on the Mac. It sends movement and click commands to the Pico over USB Serial.

## Technical History & Challenges

### The MicroPython Attempt (Failed)
The project initially attempted to use MicroPython's `aioble` and `bluetooth` modules. However, these were found to be incompatible with macOS for HID profiles.
- **The Issue**: macOS requires a strict Bluetooth security handshake (LE Secure Connections + Bonding) for HID devices. MicroPython's Bluetooth stack at the time of development could not complete this handshake, leading to a "connect-disconnect" loop where the Mac would see the mouse but immediately drop the connection.
- **The Lesson**: For BLE HID on macOS with the Pico W/2W, the official C SDK with BTstack is currently the only reliable path.

### The C SDK Solution (Success)
We switched to a standalone C project using the Raspberry Pi Pico C SDK 2.0.0 and the integrated BTstack library.
- **Implementation**: We modified the `hog_mouse_demo.c` from BTstack to include a USB Serial command parser.
- **Protocol**: The Pico listens on its USB port for a simple string protocol: `M:x,y,b\n` (where x/y are relative movement and b is the button state).
- **BTstack Configuration**: Properly configured `btstack_config.h` to enable `ENABLE_LE_SECURE_CONNECTIONS` and `SM_AUTHREQ_BONDING`, satisfy macOS security.

## Project Structure

- `bin/`: Contains the pre-built `hog_mouse_relay.uf2` firmware.
- `hog_mouse/`: The C source code and CMake configuration.
    - `main.c`: Entry point and hardware initialization.
    - `btstack_config.h`: BTstack feature defines.
    - `lwipopts.h`: Minimal networking config.
    - `CMakeLists.txt`: Build instructions.
- `mouse_controller.py`: The terminal-based Python script to control the mouse.
- `pico-sdk/`: The local copy of the SDK (used for rebuilding).

## Quick Start

### 1. Flash the Pico 2W
1.  Put the Pico 2W in **BOOTSEL mode** (Hold button while plugging into USB).
2.  Copy `bin/hog_mouse_relay.uf2` to the `RP2350` drive that appears.

### 2. Pair with macOS
1.  Open **System Settings > Bluetooth**.
2.  Find **"Apple Wireless Keyboard"** and click **Connect**.
3.  Once paired, the target machine treats the Pico as a standard Apple HID keyboard + mouse.

### 3. Run the Controller
```bash
python3 mouse_controller.py --port /dev/cu.usbmodem1101
```
Use the terminal commands:
- `m x,y` (e.g., `m 10,0` moves right)
- `b n` (e.g., `b 1` for left click, `b 0` to release)
- `s` for a square movement test pattern.

## Rebuilding the Firmware
If you wish to modify the C code:
1.  Ensure you have `cmake`, `ninja`, and `arm-none-eabi-gcc` installed.
2.  Navigate to the project and create a build directory:
    ```bash
    cd usb-ble-mouse/hog_mouse
    mkdir build
    cd build
    ```
3.  Run CMake and then build:
    ```bash
    cmake ..
    ninja
    ```
4.  The new `.uf2` will be generated inside the `usb-ble-mouse/hog_mouse/build/` folder.
