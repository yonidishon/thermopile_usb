"""Live USB capture from a Heimann HTPA USB Application Set.

Device: VID=0x32a7, PID=0x0003  ("USB HTPAd appset", Heimann Sensor GmbH)
USB class: vendor-specific (0xFF), single interface, two bulk endpoints:
    EP 0x01 OUT  -- host → device commands
    EP 0x81 IN   -- device → host frame data

Protocol (from AppsetUSB firmware source, Heimann Sensor GmbH):
--------------------------------------------------------------------
Commands are single ASCII bytes sent to EP 0x01:
    'K'  -- start temperature streaming (calibrated deci-Kelvin)
    'x'  -- stop streaming
    't'  -- start raw voltage (ADC) streaming  [do NOT use for temp]
    'G'  -- get device configuration string
    'v'  -- get firmware version string

After 'K', the device sends the ASCII string "START!" followed by a
continuous stream of binary frames.  Each frame is:

    [ DATALength × uint16 ][ 0xb0d0 ][ 0xf046 ]
     |___ pixel data ___|  |___ footer (frame end marker) ___|

For the 160×120d sensor:
    DATALength = 20 828 uint16 words
      - words   0 … 19 199  : 160×120 pixel values, deci-Kelvin
      - words 19 200 … 20 799 : 1 600 electrical offset words
                                (5 blind rows × 2 × 160 columns)
      - word  20 800           : VDD  (supply voltage reading)
      - word  20 801           : TAmb (ambient temperature reading)
      - words 20 802 … 20 825 :   24 PTAT readings (12 blocks × 2)
      - words 20 826 … 20 827 :    2 ATC readings
      Layout derived from firmware ADC.c DATALength comment for socketdig≈381:
      "(160*120)+(5 Rows*2*160)+(12 Blocks*2PTAT)+TA+VDD+(2*ATC)"
    Footer  = 0xb0d0, 0xf046  (2 words, 4 bytes, little-endian)
    Total   = 20 830 × 2 = 41 660 bytes per frame

Pixel values are uint16 deci-Kelvin (0.1 K resolution):
    celsius = (value - 2732) / 10.0

Frame synchronisation:
    Scan the byte stream for the 4-byte footer pattern b'\\xd0\\xb0\\x46\\xf0'.
    Each occurrence marks the END of a complete frame.
    Validate by checking the preceding data maps to a known sensor geometry.

Sensor auto-detection:
    Supported DATALength values and their sensors (from firmware ADC.c):
        131    →  8×8d      (64 pixels)
        390    →  16×16d   (256 pixels)
      1 290    →  32×32d   (1 024 pixels)
      2 894    →  60×40d   (2 400 pixels)
      5 776    →  84×60d   (5 040 pixels)
      6 410    →  80×64d   (5 120 pixels)
     11 774    →  120×84d  (10 080 pixels)
     20 828    →  160×120d (19 200 pixels)  ← this device
"""
from __future__ import annotations

import queue
import threading
import time
from typing import Callable

import numpy as np

VID    = 0x32A7
PID    = 0x0003
EP_OUT = 0x01    # bulk OUT  (host → device, commands)
EP_IN  = 0x81    # bulk IN   (device → host, frame data)

# Keep private aliases so internal code is unchanged.
_VID, _PID, _EP_OUT, _EP_IN = VID, PID, EP_OUT, EP_IN


def dk_to_celsius(dk: float) -> float:
    """Convert a deci-Kelvin value to degrees Celsius."""
    return (dk - 2732) / 10.0

# Frame footer: uint16 0xb0d0 followed by 0xf046, little-endian
_FOOTER = b'\xd0\xb0\x46\xf0'
_FOOTER_LEN = len(_FOOTER)   # 4 bytes

# Firmware DATALength → (columns, rows, pixel_count)
_SENSOR_GEOMETRY: dict[int, tuple[int, int, int]] = {
    131:    (8,   8,   64),
    390:    (16,  16,  256),
    1290:   (32,  32,  1024),
    2894:   (60,  40,  2400),
    5776:   (84,  60,  5040),
    6410:   (80,  64,  5120),
    11774:  (120, 84,  10080),
    20828:  (160, 120, 19200),
}

# USB read chunk size must be a multiple of maxPacketSize (512 for HS bulk)
_READ_CHUNK = 4096


class USBLiveReader:
    """Stream thermal frames from the Heimann USB HTPAd Application Set.

    Usage::

        reader = USBLiveReader()
        reader.start()
        ...
        frame = reader.get_latest_frame()   # np.ndarray shape (rows, cols) uint16
        ...
        reader.stop()

    Frame values are uint16 deci-Kelvin (calibrated by the firmware).
    Convert to Celsius: ``(frame - 2732) / 10.0``.

    ``reader.raw_adc_mode`` is None until the first frame, then False
    (we always request temperature / deci-Kelvin mode via the 'K' command).

    ``reader.meta_raw`` is the last raw metadata block (uint16 array) for
    diagnostic use; exact layout for 160×120d is not yet documented.

    ``reader.sensor_geometry`` is (cols, rows, pixel_count) once the first
    frame has been decoded, or None before that.

    Requires *pyusb* and libusb1.  Install the udev rule so the device node
    is user-accessible::

        sudo cp 99-heimann-htpa.rules /etc/udev/rules.d/
        sudo udevadm control --reload-rules && sudo udevadm trigger
    """

    def __init__(self) -> None:
        try:
            import usb.core
            import usb.util
        except ImportError as exc:
            raise ImportError(
                "pyusb is required for live USB capture.\n"
                "Install it with:  uv pip install pyusb"
            ) from exc

        dev = usb.core.find(idVendor=_VID, idProduct=_PID)
        if dev is None:
            raise IOError(
                f"Heimann USB HTPA sensor not found "
                f"(VID={_VID:#06x}, PID={_PID:#06x}).\n"
                "Is the device plugged in and the udev rule installed?"
            )

        # Detach any kernel driver that claimed the interface.
        try:
            if dev.is_kernel_driver_active(0):
                dev.detach_kernel_driver(0)
        except Exception:
            pass

        dev.set_configuration()
        usb.util.claim_interface(dev, 0)

        # On Windows, set_configuration() with the already-active configuration
        # does not reset endpoint halt state from previous sessions.  Clear both
        # bulk pipes explicitly so stale halts from a prior run don't cause
        # immediate timeouts on the first transfer.
        for ep in (_EP_OUT, _EP_IN):
            try:
                dev.clear_halt(ep)
            except Exception:
                pass

        self._dev = dev
        self._usb_util = usb.util

        self._queue: queue.Queue[np.ndarray] = queue.Queue(maxsize=4)
        self._running = False
        self._thread: threading.Thread | None = None

        self._frames_received: int = 0
        self._error: str | None = None
        self._sensor_geometry: tuple[int, int, int] | None = None   # (cols, rows, n_pixels)
        self._meta_raw: np.ndarray | None = None                    # last metadata block

        # Always False after first frame (we only ever start 'K'/temperature mode).
        # None until the first frame arrives, matching the previous API contract.
        self._raw_adc_mode: bool | None = None

        # Optional callback for raw BDS recording.  When set, called from the
        # USB background thread with words[:data_length] (pixels + metadata,
        # 20 828 uint16 words) for every decoded frame.
        self.raw_frame_callback: Callable[[np.ndarray], None] | None = None

    # ------------------------------------------------------------------ #
    #  Public API                                                          #
    # ------------------------------------------------------------------ #

    def start(self) -> None:
        """Start the background USB reader thread."""
        self._running = True
        self._thread = threading.Thread(
            target=self._loop, daemon=True, name="htpa-usb-reader"
        )
        self._thread.start()

    def stop(self) -> None:
        """Stop the reader thread and release the USB interface."""
        self._running = False
        # Try to send stop command before joining.
        try:
            self._dev.write(_EP_OUT, b'x', timeout=500)
        except Exception:
            pass
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        try:
            self._usb_util.release_interface(self._dev, 0)
        except Exception:
            pass

    def get_latest_frame(self) -> np.ndarray | None:
        """Return the most recently decoded frame (uint16 deci-Kelvin), or None."""
        frame: np.ndarray | None = None
        try:
            while True:
                frame = self._queue.get_nowait()
        except queue.Empty:
            pass
        return frame

    @property
    def frames_received(self) -> int:
        return self._frames_received

    @property
    def error(self) -> str | None:
        return self._error

    @property
    def sensor_geometry(self) -> tuple[int, int, int] | None:
        """(cols, rows, pixel_count) once the first frame arrives, else None."""
        return self._sensor_geometry

    @property
    def resolution(self) -> tuple[int, int] | None:
        """(width, height) in pixels, or None before first frame."""
        if self._sensor_geometry is None:
            return None
        cols, rows, _ = self._sensor_geometry
        return (cols, rows)

    @property
    def raw_adc_mode(self) -> bool | None:
        """None until first frame; False thereafter (always temperature/'K' mode)."""
        return self._raw_adc_mode

    @property
    def meta_raw(self) -> np.ndarray | None:
        """Last raw metadata block (uint16 array) - for diagnostics."""
        return self._meta_raw

    # ------------------------------------------------------------------ #
    #  Background thread                                                   #
    # ------------------------------------------------------------------ #

    def _loop(self) -> None:
        # --- Initialise: stop any in-progress stream, then start temp mode ---
        try:
            self._dev.write(_EP_OUT, b'x', timeout=1000)
        except Exception:
            pass
        time.sleep(0.1)

        # Flush any stale data from the IN endpoint.
        try:
            while True:
                self._dev.read(_EP_IN, _READ_CHUNK, timeout=100)
        except Exception:
            pass

        # Start temperature streaming.
        try:
            self._dev.write(_EP_OUT, b'K', timeout=1000)
        except Exception as exc:
            self._error = f"Failed to send 'K' command: {exc}"
            return

        # Consume the ASCII "START!" response (up to 64 bytes, best-effort).
        # The binary frame data follows immediately after.
        try:
            self._dev.read(_EP_IN, 64, timeout=2000)
        except Exception:
            pass  # timeout is fine - binary data may have already arrived

        self._error = "Waiting for first frame..."

        # --- Main read loop ---
        # Each frame is sent by the firmware as a single USB bulk transfer.
        # A transfer ends with a short (< max-packet-size) USB packet.
        # Strategy: accumulate chunks; when a short packet arrives the
        # transfer is complete and buf holds exactly one frame.
        # The footer (0xb0d0 / 0xf046) provides secondary validation - it
        # must NOT be used as the primary frame delimiter because the same
        # 4-byte pattern can appear legitimately inside pixel or metadata data.
        buf = bytearray()

        while self._running:
            try:
                chunk = bytes(self._dev.read(_EP_IN, _READ_CHUNK, timeout=1000))
            except Exception as exc:
                err = str(exc)
                if "TIMEOUT" not in err.upper():
                    self._error = err
                time.sleep(0.01)
                continue

            buf.extend(chunk)

            # A short chunk (< read request size) means the USB transfer ended,
            # i.e. the device sent a short/zero-length packet after the frame.
            if len(chunk) < _READ_CHUNK:
                # Validate: last 4 bytes must be the documented frame footer.
                if len(buf) >= _FOOTER_LEN and bytes(buf[-_FOOTER_LEN:]) == _FOOTER:
                    total_words = len(buf) // 2
                    data_length = total_words - 2       # subtract 2 footer words
                    geom = _SENSOR_GEOMETRY.get(data_length)
                    if geom is not None:
                        words = np.frombuffer(buf, dtype='<u2').copy()
                        self._emit_frame(words, data_length, geom)
                    else:
                        self._error = (
                            f"Unrecognised frame size: {len(buf)} B "
                            f"({total_words} words, data_length={data_length})"
                        )
                else:
                    # Short packet with no valid footer: partial / corrupted frame.
                    # Discard silently - next short packet will start fresh.
                    pass
                buf.clear()

    def _emit_frame(
        self, words: np.ndarray, data_length: int, geom: tuple[int, int, int]
    ) -> None:
        """Push a uint16 deci-Kelvin image to the queue."""
        cols, rows, n_pixels = geom

        if self._sensor_geometry is None:
            self._sensor_geometry = geom
            self._raw_adc_mode = False   # 'K' mode - always deci-Kelvin

        # Pixel data: uint16 deci-Kelvin, shape (rows, cols)
        image = words[:n_pixels].reshape(rows, cols).copy()

        # Metadata (PTAT, VDD, electrical offsets, ATC) - kept for diagnostics.
        # Exact field layout for 160×120d is not yet documented.
        self._meta_raw = words[n_pixels:data_length].copy()

        self._frames_received += 1
        self._error = None

        cb = self.raw_frame_callback
        if cb is not None:
            cb(words[:data_length].copy())

        try:
            self._queue.put_nowait(image)
        except queue.Full:
            try:
                self._queue.get_nowait()
                self._queue.put_nowait(image)
            except queue.Empty:
                pass
