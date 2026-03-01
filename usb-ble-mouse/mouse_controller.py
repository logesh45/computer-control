import serial
import time
import sys
import argparse

def print_help():
    print("\nTerminal Mouse Control")
    print("Commands:")
    print("  m x,y     - Move mouse by relative x,y (e.g., 'm 10,0')")
    print("  b n       - Click button (0: None, 1: Left, 2: Right, 4: Middle)")
    print("  s         - Send square pattern test")
    print("  q         - Quit")

def send_move(ser, x, y, b=0):
    cmd = f"M:{x},{y},{b}\n"
    ser.write(cmd.encode())

def main():
    parser = argparse.ArgumentParser(description='Control Pico BLE Mouse via USB Serial')
    parser.add_argument('--port', default='/dev/cu.usbmodem1101', help='Serial port for Pico')
    parser.add_argument('--baud', type=int, default=115200, help='Baud rate')
    args = parser.parse_args()

    try:
        ser = serial.Serial(args.port, args.baud, timeout=0.1)
        print(f"Connected to Pico on {args.port}")
        print_help()
        
        while True:
            line = input("\nControl > ").strip().lower()
            
            if not line:
                continue
                
            if line == 'q':
                break
            elif line == 's':
                print("Running square pattern...")
                for x, y in [(10, 0)]*10 + [(0, 10)]*10 + [(-10, 0)]*10 + [(0, -10)]*10:
                    send_move(ser, x, y)
                    time.sleep(0.05)
            elif line.startswith('m'):
                try:
                    # Remove 'm' and any leading space
                    cmd = line[1:].strip()
                    parts = cmd.split(',')
                    x = int(parts[0])
                    y = int(parts[1])
                    print(f"Moving: {x}, {y}")
                    send_move(ser, x, y)
                except Exception as e:
                    print(f"Invalid move format: {e}. Use 'm x,y'")
            elif line.startswith('b '):
                try:
                    b = int(line[2:])
                    send_move(ser, 0, 0, b)
                    time.sleep(0.1)
                    send_move(ser, 0, 0, 0) # Release
                except:
                    print("Invalid button format. Use 'b n'")
            else:
                print_help()
                
    except KeyboardInterrupt:
        print("\nStopping...")
    except Exception as e:
        print(f"Error: {e}")
    finally:
        if 'ser' in locals() and ser.is_open:
            ser.close()

if __name__ == "__main__":
    main()
