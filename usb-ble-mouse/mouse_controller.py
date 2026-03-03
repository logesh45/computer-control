"""Interactive terminal controller for the Pico 2W BLE HID relay.

Binary protocol (matches hid_relay.c):
  0x01 dx:i8 dy:i8 wheel:i8 buttons:u8  — mouse report  (5 bytes)
  0x02 modifier:u8 keycode:u8            — key down      (3 bytes)
  0x03                                   — key release   (1 byte)

Commands:
  m x,y      Move mouse by relative x,y  (e.g. 'm 50,-20')
  b n        Click button  (1=left  2=right  4=middle)
  s          Square pattern test
  k keyname  Press a key  (e.g. 'k a'  'k enter'  'k space')
  t text     Type a string  (e.g. 't hello world')
  r          Record mode: type something, countdown, then relay it to target
  q          Quit
"""

import argparse
import struct
import sys
import time

import serial

# ── USB HID modifier bits ────────────────────────────────────────────────────
MOD = {
    "ctrl": 0x01, "shift": 0x02, "alt": 0x04, "opt": 0x04,
    "cmd": 0x08, "gui": 0x08, "win": 0x08,
}

# ── USB HID keycodes ─────────────────────────────────────────────────────────
KEY_MAP = {
    **{c: 0x04 + i for i, c in enumerate("abcdefghijklmnopqrstuvwxyz")},
    "1": 0x1E, "2": 0x1F, "3": 0x20, "4": 0x21, "5": 0x22,
    "6": 0x23, "7": 0x24, "8": 0x25, "9": 0x26, "0": 0x27,
    "enter": 0x28, "return": 0x28, "esc": 0x29, "escape": 0x29,
    "backspace": 0x2A, "tab": 0x2B, "space": 0x2C, " ": 0x2C,
    "f1": 0x3A, "f2": 0x3B, "f3": 0x3C, "f4": 0x3D,
    "f5": 0x3E, "f6": 0x3F, "f7": 0x40, "f8": 0x41,
    "f9": 0x42, "f10": 0x43, "f11": 0x44, "f12": 0x45,
    "right": 0x4F, "left": 0x50, "down": 0x51, "up": 0x52,
    "delete": 0x4C, "home": 0x4A, "end": 0x4D,
    "pageup": 0x4B, "pagedown": 0x4E,
}

SHIFT_CHARS = {
    **{c.upper(): c for c in "abcdefghijklmnopqrstuvwxyz"},
    "!": "1", "@": "2", "#": "3", "$": "4", "%": "5",
    "^": "6", "&": "7", "*": "8", "(": "9", ")": "0",
    "_": "-", "+": "=", "{": "[", "}": "]", "|": "\\",
    ":": ";", '"': "'", "<": ",", ">": ".", "?": "/", "~": "`",
}


def send_mouse(ser, dx, dy, wheel=0, buttons=0):
    dx  = max(-127, min(127, int(dx)))
    dy  = max(-127, min(127, int(dy)))
    ser.write(struct.pack("=BbbbB", 0x01, dx, dy, wheel, buttons))


def send_key(ser, modifier, keycode, hold_ms=15):
    ser.write(struct.pack("=BBB", 0x02, modifier, keycode))
    time.sleep(hold_ms / 1000)
    ser.write(bytes([0x03]))


def type_text(ser, text, interval_ms=15, hold_ms=15):
    for ch in text:
        if ch in SHIFT_CHARS:
            base = SHIFT_CHARS[ch]
            kc = KEY_MAP.get(base, 0)
            send_key(ser, 0x02, kc, hold_ms)
        elif ch.lower() in KEY_MAP:
            send_key(ser, 0x00, KEY_MAP[ch.lower()], hold_ms)
        else:
            print(f"  (skipping unknown char {ch!r})")
        time.sleep(interval_ms / 1000)


def print_help():
    print(__doc__)


def main():
    parser = argparse.ArgumentParser(description="Pico BLE HID relay interactive controller")
    parser.add_argument("--port", default="/dev/tty.usbmodem101")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--interval", type=int, default=15,
                        help="ms between keystrokes (default 15, increase if keys are dropped)")
    parser.add_argument("--hold", type=int, default=15,
                        help="ms to hold each key down (default 15)")
    args = parser.parse_args()

    try:
        ser = serial.Serial(args.port, args.baud, timeout=0.1)
        chars_per_sec = 1000 / (args.hold + args.interval)
        print(f"Connected on {args.port}  |  hold={args.hold}ms  interval={args.interval}ms  (~{chars_per_sec:.0f} chars/sec)")
        print_help()

        while True:
            try:
                line = input("Control > ").strip()
            except EOFError:
                break
            if not line:
                continue

            cmd = line[0].lower()

            if cmd == "q":
                break

            elif cmd == "s":
                print("Square pattern…")
                steps = 20
                for dx, dy in [(5, 0)] * steps + [(0, 5)] * steps + [(-5, 0)] * steps + [(0, -5)] * steps:
                    send_mouse(ser, dx, dy)
                    time.sleep(0.03)
                print("Done.")

            elif cmd == "m":
                try:
                    parts = line[1:].strip().split(",")
                    x, y = int(parts[0]), int(parts[1])
                    send_mouse(ser, x, y)
                    print(f"Moved ({x}, {y})")
                except Exception as e:
                    print(f"Bad format — use: m x,y  ({e})")

            elif cmd == "b":
                try:
                    btn = int(line[1:].strip())
                    send_mouse(ser, 0, 0, buttons=btn)
                    time.sleep(0.05)
                    send_mouse(ser, 0, 0, buttons=0)
                    print(f"Clicked button {btn}")
                except Exception as e:
                    print(f"Bad format — use: b n  ({e})")

            elif cmd == "k":
                key = line[1:].strip().lower()
                mod = 0
                kc  = KEY_MAP.get(key, 0)
                if not kc:
                    print(f"Unknown key: {key!r}")
                else:
                    send_key(ser, mod, kc)
                    print(f"Pressed {key}")

            elif cmd == "r":
                text = input("  Type what you want to send: ").strip()
                if not text:
                    print("  (nothing to send)")
                    continue
                countdown = 5
                print(f"  Sending {len(text)} chars in ", end="", flush=True)
                for i in range(countdown, 0, -1):
                    print(f"{i}…", end=" ", flush=True)
                    time.sleep(1)
                print("Sending!")
                type_text(ser, text, interval_ms=args.interval, hold_ms=args.hold)
                print(f"  Done — sent: {text!r}")

            elif cmd == "t":
                text = line[1:].strip()
                print(f"Typing: {text!r}")
                type_text(ser, text, interval_ms=args.interval, hold_ms=args.hold)
                print("Done.")

            else:
                print_help()

    except KeyboardInterrupt:
        print("\nStopped.")
    except Exception as e:
        print(f"Error: {e}")
    finally:
        if "ser" in locals() and ser.is_open:
            ser.close()


if __name__ == "__main__":
    main()
