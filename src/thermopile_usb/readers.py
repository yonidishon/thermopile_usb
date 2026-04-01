from __future__ import annotations

import re
from pathlib import Path

import numpy as np

from .usb_reader import _SENSOR_GEOMETRY


def _detect_bds_geometry(total_words: int) -> tuple[int, int, int, int] | None:
    """Infer (data_length, cols, rows, pixel_count) from payload word count.

    Returns None if the count matches zero or more than one known sensor.
    """
    matches = [
        (dl, cols, rows, n)
        for dl, (cols, rows, n) in _SENSOR_GEOMETRY.items()
        if total_words % dl == 0
    ]
    return matches[0] if len(matches) == 1 else None


class BDSReader:
    """Reads Heimann-style .BDS thermal sensor recordings.

    The sensor geometry (resolution, frame word count) is auto-detected from
    the file payload size.  Pass ``data_length`` explicitly if auto-detection
    is ambiguous (e.g. a single-frame file from an unusual sensor).
    """

    def __init__(self, path: str | Path, data_length: int | None = None) -> None:
        self.path = Path(path)
        raw = self.path.read_bytes()
        header_end = raw.index(b"\n")
        self.header = self._parse_header(raw[:header_end].decode("ascii"))
        words = np.frombuffer(raw[header_end + 1:], dtype="<u2")
        total_words = len(words)

        if data_length is not None:
            geom = _SENSOR_GEOMETRY.get(data_length)
            if geom is None:
                raise ValueError(
                    f"Unknown data_length {data_length}; "
                    f"known values: {sorted(_SENSOR_GEOMETRY)}"
                )
            cols, rows, n_pixels = geom
        else:
            detected = _detect_bds_geometry(total_words)
            if detected is None:
                raise ValueError(
                    f"Cannot auto-detect sensor geometry from {total_words} words; "
                    f"pass data_length= explicitly"
                )
            data_length, cols, rows, n_pixels = detected

        self._data_length = data_length
        self._cols = cols
        self._rows = rows
        self._n_pixels = n_pixels
        self._frames = words
        self._frame_count = total_words // data_length

    @staticmethod
    def _parse_header(header_str: str) -> dict[str, str]:
        result = {}
        pattern = r"(ARRAYTYPE|MBIT|REFCAL|T|ProtocolType)=([^A-Z]*?)(?=[A-Z]|$)"
        for match in re.finditer(pattern, header_str):
            result[match.group(1)] = match.group(2)
        return result

    @property
    def frame_count(self) -> int:
        return self._frame_count

    @property
    def resolution(self) -> tuple[int, int]:
        return (self._cols, self._rows)

    def get_frame(self, index: int) -> np.ndarray:
        if index < 0 or index >= self._frame_count:
            raise IndexError(f"Frame {index} out of range [0, {self._frame_count})")
        start = index * self._data_length
        pixels = self._frames[start : start + self._n_pixels].copy()
        return pixels.reshape(self._rows, self._cols)


class BDSWriter:
    """Write a Heimann-format .BDS file from raw uint16 frame arrays.

    Each frame must be a 1-D uint16 array of exactly ``data_length`` words
    (pixel values followed by metadata words).  Footer words are NOT written.

    The default ``data_length=20828`` and ``array_type="18"`` match the
    160×120d sensor.  Pass different values for other sensor geometries.
    """

    def __init__(
        self,
        path: str | Path,
        data_length: int = 20828,
        array_type: str = "18",
    ) -> None:
        self.path = Path(path)
        self._data_length = data_length
        header = (
            f"ARRAYTYPE={array_type}MBIT=12REFCAL=0T=YProtocolType=0(deciK)\n"
        ).encode("ascii")
        self._fh = self.path.open("wb")
        self._fh.write(header)
        self._frames_written = 0

    def write_frame(self, words: np.ndarray) -> None:
        """Append one frame (``data_length`` uint16 words) to the file."""
        if words.size != self._data_length:
            raise ValueError(
                f"Expected {self._data_length} words per frame, got {words.size}"
            )
        self._fh.write(words.astype("<u2").tobytes())
        self._frames_written += 1

    def close(self) -> None:
        """Flush and close the file."""
        self._fh.flush()
        self._fh.close()

    def __enter__(self) -> "BDSWriter":
        return self

    def __exit__(self, *_) -> None:
        self.close()

    @property
    def frames_written(self) -> int:
        return self._frames_written
