"""Smoke test for the thermopile_usb package on Linux.

Run after installing the compiled wheel into a venv:

    pytest tests/test_smoke_linux.py -v
    pytest tests/test_smoke_linux.py -v -m live   # with sensor plugged in

The live test requires the udev rule to be installed:
    sudo cp 99-heimann-htpa.rules /etc/udev/rules.d/
    sudo udevadm control --reload-rules && sudo udevadm trigger
"""
import time
import numpy as np
import pytest


def test_imports():
    """Package imports without error (no sensor required)."""
    from thermopile_usb import USBLiveReader, BDSReader, BDSWriter, dk_to_celsius
    assert callable(dk_to_celsius)


def test_vid_pid_constants():
    from thermopile_usb import VID, PID
    assert VID == 0x32A7
    assert PID == 0x0003


def test_dk_to_celsius():
    from thermopile_usb import dk_to_celsius
    assert dk_to_celsius(2732) == pytest.approx(0.0)
    assert dk_to_celsius(2982) == pytest.approx(25.0)
    assert dk_to_celsius(3232) == pytest.approx(50.0)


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


def test_bds_header(tmp_path):
    """BDSWriter writes the expected ASCII header."""
    from thermopile_usb import BDSWriter
    path = tmp_path / "hdr.BDS"
    BDSWriter(path).close()
    raw = path.read_bytes()
    assert raw.startswith(b"ARRAYTYPE=18MBIT=12REFCAL=0T=YProtocolType=0(deciK)\n")


def test_bds_auto_detect_multi_frame(tmp_path):
    """BDSReader auto-detects 160x120 geometry from a 3-frame file."""
    from thermopile_usb import BDSReader, BDSWriter
    path = tmp_path / "multi.BDS"
    rng = np.random.default_rng(7)
    frames = [rng.integers(2800, 3200, size=20828, dtype=np.uint16) for _ in range(3)]
    with BDSWriter(path) as w:
        for f in frames:
            w.write_frame(f)
    reader = BDSReader(path)
    assert reader.frame_count == 3
    assert reader.resolution == (160, 120)


def test_usb_reader_not_importable_without_device():
    """USBLiveReader raises IOError (not ImportError) when sensor is absent."""
    from thermopile_usb import USBLiveReader
    with pytest.raises((IOError, OSError)):
        USBLiveReader()


@pytest.mark.live
def test_live_sensor():
    """Connect to HTPA 160×120d and receive at least one frame.

    Requires the physical sensor and the udev rule installed.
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
    assert frame.min() > 2500, f"Values too low: min={frame.min()}"
    assert frame.max() < 4000, f"Values too high: max={frame.max()}"
