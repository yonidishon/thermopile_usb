"""Smoke test for the thermopile_usb package on Windows.

Run on the Windows VM after installing the compiled wheel:

    pip install thermopile_usb-<version>-cp311-cp311-win_amd64.whl
    python -m pytest tests/test_smoke_win.py -v

The sensor (VID=0x32A7, PID=0x0003) must be plugged in and the WinUSB
driver installed via Zadig before running the live test.
"""
import time
import numpy as np
import pytest


def test_imports():
    """Package imports without error (no sensor required)."""
    from thermopile_usb import USBLiveReader, BDSReader, BDSWriter, dk_to_celsius
    assert callable(dk_to_celsius)


def test_dk_to_celsius():
    from thermopile_usb import dk_to_celsius
    assert dk_to_celsius(2732) == pytest.approx(0.0)
    assert dk_to_celsius(2982) == pytest.approx(25.0)


def test_bds_roundtrip(tmp_path):
    """BDSWriter + BDSReader round-trip without a sensor."""
    from thermopile_usb import BDSReader, BDSWriter
    path = tmp_path / "test.BDS"
    rng = np.random.default_rng(42)
    pixels = rng.integers(2800, 3200, size=19200, dtype=np.uint16)
    meta   = rng.integers(0, 65535, size=1628,  dtype=np.uint16)
    frame  = np.concatenate([pixels, meta]).astype("<u2")

    with BDSWriter(path) as w:
        w.write_frame(frame)

    reader = BDSReader(path)
    assert reader.frame_count == 1
    assert reader.resolution == (160, 120)
    assert np.array_equal(reader.get_frame(0), pixels.reshape(120, 160))


@pytest.mark.live
def test_live_sensor():
    """Connect to HTPA 160×120d and receive at least one frame.

    Requires the physical sensor and WinUSB driver.
    Run with:  pytest -m live
    """
    from thermopile_usb import USBLiveReader
    reader = USBLiveReader()
    reader.start()
    frame = None
    for _ in range(30):
        time.sleep(0.5)
        frame = reader.get_latest_frame()
        if frame is not None:
            break
    reader.stop()

    assert frame is not None, (
        f"No frame received in 15 s. Last error: {reader.error}"
    )
    assert frame.shape == (120, 160), f"Unexpected shape: {frame.shape}"
    assert frame.dtype == np.uint16
    # Sanity: pixel values should be in a plausible deci-Kelvin range (0°C–100°C)
    assert frame.min() > 2500, f"Values too low: min={frame.min()}"
    assert frame.max() < 4000, f"Values too high: max={frame.max()}"
