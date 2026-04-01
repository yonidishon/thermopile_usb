# thermopile-usb

Python driver for the Heimann Sensor HTPA USB Application Set under Linux and Windows.

Provides live USB streaming, BDS file recording, and BDS file reading for all
supported sensor geometries (8×8d through 160×120d). No official Linux or
Python API is available from Heimann - this library fills that gap.

## Supported sensors

| DATALength | Sensor    | Pixels  |
|------------|-----------|---------|
| 131        | 8×8d      | 64      |
| 390        | 16×16d    | 256     |
| 1 290      | 32×32d    | 1 024   |
| 2 894      | 60×40d    | 2 400   |
| 5 776      | 84×60d    | 5 040   |
| 6 410      | 80×64d    | 5 120   |
| 11 774     | 120×84d   | 10 080  |
| 20 828     | 160×120d  | 19 200  |

Sensor geometry is auto-detected from the USB frame size at runtime.

---

## Installation

```bash
pip install thermopile_usb-<version>-<platform>.whl
```

Dependencies: `numpy`, `pyusb`. The `libusb` native library must also be
present - see platform-specific setup below.

---

## Linux setup

**1. Install libusb**

```bash
sudo apt install libusb-1.0-0   # Debian / Ubuntu
sudo dnf install libusb1        # Fedora / RHEL
```

**2. Install the udev rule** (allows non-root access to the device)

```bash
sudo cp 99-heimann-htpa.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules && sudo udevadm trigger
```

**3. Install the wheel**

```bash
uv venv ~/venvs/thermopile_usb_venv
source ~/venvs/thermopile_usb_venv/bin/activate
uv pip install thermopile_usb-<version>-linux_x86_64.whl
```

---

## Windows setup

### Requirements

- Python 3.11+
- Microsoft Visual C++ Redistributable (usually already present)
- `libusb-1.0.dll` version 1.0.24 or later
- WinUSB driver for the sensor installed via Zadig

### Step 1 - install libusb

Download the latest `libusb-X.X.XX-binaries.7z` from the
[libusb releases page](https://github.com/libusb/libusb/releases).
Extract and copy `VS2019\MS64\dll\libusb-1.0.dll` into your Python
environment's `Scripts\` folder (e.g. `C:\venvs\thermopile_usb_venv\Scripts\`).

### Step 2 - install the WinUSB driver via Zadig

1. Plug in the sensor
2. Download and run [Zadig](https://zadig.akeo.ie/) **as administrator**
3. Options → **List All Devices**
4. Select **USB HTPAd appset** (VID=0x32A7 / PID=0x0003)
5. Select **WinUSB** in the driver dropdown
6. Click **Install Driver** (or Replace Driver)

### Step 3 - install the wheel

```powershell
uv venv C:\venvs\thermopile_usb_venv
C:\venvs\thermopile_usb_venv\Scripts\Activate.ps1   # or activate.bat in cmd
uv pip install thermopile_usb-<version>-win_amd64.whl
```

### VMware Workstation note

If running inside a VMware VM:

- Set the VM's USB controller to **USB 2.0** (VM → Settings → USB Controller →
  USB compatibility). USB 3.x mode causes bulk transfer failures with this
  device.
- Connect the sensor via VM menu → Removable Devices → USB HTPAd appset →
  Connect **before** running any Python code that opens the device.
- If a script exits without calling `stop()` (e.g. a crash), unplug and
  replug the sensor before the next run to clear the endpoint state.

---

## Quick start

```python
from thermopile_usb import USBLiveReader, dk_to_celsius

reader = USBLiveReader()
reader.start()

import time
time.sleep(2)  # wait for frames to arrive

frame = reader.get_latest_frame()   # numpy uint16 array, shape (rows, cols)
if frame is not None:
    print(f"Resolution : {reader.resolution}")
    print(f"Centre pixel: {dk_to_celsius(frame[frame.shape[0]//2, frame.shape[1]//2]):.1f} °C")

reader.stop()
```

See `examples/record_10s.py` for a complete recording example.

---

## API reference

### `USBLiveReader`

```python
reader = USBLiveReader()
reader.start()
frame = reader.get_latest_frame()   # np.ndarray (rows, cols) uint16, or None
reader.stop()
```

| Attribute / property   | Type                          | Description                              |
|------------------------|-------------------------------|------------------------------------------|
| `frames_received`      | `int`                         | Total frames decoded since `start()`     |
| `error`                | `str \| None`                  | Last error string, or None if OK         |
| `resolution`           | `tuple[int,int] \| None`       | `(cols, rows)` once first frame arrives  |
| `sensor_geometry`      | `tuple[int,int,int] \| None`   | `(cols, rows, pixel_count)`              |
| `meta_raw`             | `np.ndarray \| None`           | Last raw metadata block (diagnostics)    |
| `raw_frame_callback`   | `Callable[[np.ndarray], None]` | Optional callback for every raw frame    |

`raw_frame_callback` receives the full `data_length`-word uint16 array
(pixels + metadata, no footer) for each decoded frame. Called from the USB
background thread - keep it fast and non-blocking.

### `BDSWriter`

```python
with BDSWriter("output.BDS") as w:
    w.write_frame(words)   # uint16 array of data_length words
```

`data_length` defaults to 20 828 (160×120d). Pass `data_length=` explicitly
for other sensors.

### `BDSReader`

```python
reader = BDSReader("recording.BDS")
print(reader.frame_count, reader.resolution)
frame = reader.get_frame(0)   # np.ndarray (rows, cols) uint16
```

Sensor geometry is auto-detected from the file payload size.

### `dk_to_celsius(dk)`

Converts a deci-Kelvin uint16 value to degrees Celsius.

```python
celsius = dk_to_celsius(frame)   # works on scalars and numpy arrays
```

---

## License

Proprietary - personal and research use only.
See `LICENSE` for terms. Commercial use requires written permission.
