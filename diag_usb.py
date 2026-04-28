"""USB diagnostic script - run on Windows to identify communication issues.

Usage:
    python diag_usb.py
"""
import usb.core
import usb.util

VID = 0x32A7
PID = 0x0003

print(f"Searching for VID={VID:#06x} PID={PID:#06x} ...")
dev = usb.core.find(idVendor=VID, idProduct=PID)

if dev is None:
    print("FAIL: device not found - check USB passthrough and Zadig driver")
    raise SystemExit(1)

print(f"OK: device found")
try:
    print(f"     manufacturer : {dev.manufacturer}")
    print(f"     product      : {dev.product}")
except Exception as e:
    print(f"     (could not read strings: {e})")

# --- Configuration and endpoints ---
print("\n--- Endpoint map ---")
try:
    cfg = dev.get_active_configuration()
    print(f"Active configuration: {cfg.bConfigurationValue}")
    for intf in cfg:
        print(f"  Interface {intf.bInterfaceNumber} alt={intf.bAlternateSetting}")
        for ep in intf:
            direction = "IN " if ep.bEndpointAddress & 0x80 else "OUT"
            t = {0: "CTRL", 2: "BULK", 3: "INT"}.get(
                usb.util.endpoint_type(ep.bmAttributes), "?"
            )
            print(f"    EP {ep.bEndpointAddress:#04x}  {direction}  {t}  maxPacket={ep.wMaxPacketSize}")
except Exception as e:
    print(f"  get_active_configuration error: {e}")

# --- dev.reset() (software replug - resets device and VMware pipe state) ---
import time
print("\n--- dev.reset() ---")
try:
    dev.reset()
    print("OK: device reset issued, waiting 1 s for re-enumeration ...")
    time.sleep(1.0)
except usb.core.USBError as e:
    print(f"USBError: {e}")
except Exception as e:
    print(f"ERROR: {e}")

# Re-find the device - reset may invalidate the handle
print("\n--- re-find device after reset ---")
dev = usb.core.find(idVendor=VID, idProduct=PID)
if dev is None:
    print("FAIL: device not found after reset")
    raise SystemExit(1)
print("OK")

# --- set_configuration ---
print("\n--- set_configuration ---")
try:
    dev.set_configuration()
    print("OK")
except usb.core.USBError as e:
    print(f"USBError (may be harmless on Windows): {e}")
except Exception as e:
    print(f"ERROR: {e}")

# --- claim_interface ---
print("\n--- claim_interface ---")
try:
    usb.util.claim_interface(dev, 0)
    print("OK")
except usb.core.USBError as e:
    print(f"USBError: {e}")
except Exception as e:
    print(f"ERROR: {e}")

# --- clear halt ---
print("\n--- clear_halt EP 0x01 and EP 0x81 ---")
for ep in (0x01, 0x81):
    try:
        dev.clear_halt(ep)
        print(f"OK: EP {ep:#04x}")
    except usb.core.USBError as e:
        print(f"  EP {ep:#04x} USBError (may be harmless if not halted): {e}")
    except Exception as e:
        print(f"  EP {ep:#04x} ERROR: {e}")

# --- write 'x' (stop command) ---
print("\n--- write b'x' to EP 0x01 (stop, 2 s timeout) ---")
try:
    n = dev.write(0x01, b'x', timeout=2000)
    print(f"OK: sent {n} byte(s)")
except usb.core.USBError as e:
    print(f"USBError: {e}")
except Exception as e:
    print(f"ERROR: {e}")

# --- flush stale IN data (mirrors _loop startup) ---
print("\n--- sleep 0.1 s then flush stale IN data ---")
time.sleep(0.1)
flushed = 0
try:
    while True:
        dev.read(0x81, 4096, timeout=100)
        flushed += 1
except Exception:
    pass
print(f"OK: flushed {flushed} chunk(s)")

# --- write 'K' (start temperature streaming) ---
print("\n--- write b'K' to EP 0x01 (start stream, 2 s timeout) ---")
try:
    n = dev.write(0x01, b'K', timeout=2000)
    print(f"OK: sent {n} byte(s)")
except usb.core.USBError as e:
    print(f"USBError: {e}")
except Exception as e:
    print(f"ERROR: {e}")

# --- read response ('START!' string) ---
print("\n--- read EP 0x81 (expect 'START!', 3 s timeout) ---")
try:
    data = bytes(dev.read(0x81, 64, timeout=3000))
    printable = data.decode("ascii", errors="replace").strip()
    print(f"OK: received {len(data)} bytes: {printable!r}")
except usb.core.USBError as e:
    print(f"USBError: {e}")
except Exception as e:
    print(f"ERROR: {e}")

# --- read one raw frame chunk ---
print("\n--- read EP 0x81 (first frame chunk, 5 s timeout) ---")
try:
    data = bytes(dev.read(0x81, 4096, timeout=5000))
    print(f"OK: received {len(data)} bytes, first 8 words: "
          f"{list(__import__('struct').unpack('<8H', data[:16]))}")
except usb.core.USBError as e:
    print(f"USBError: {e}")
except Exception as e:
    print(f"ERROR: {e}")

print("\n--- done ---")
