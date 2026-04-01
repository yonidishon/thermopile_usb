"""Record 10 seconds of live thermal data to a .BDS file.

Usage:
    python record_10s.py [output_path]

If output_path is omitted the file is written to test.BDS in the current
directory.

The resulting file can be opened with BDSReader:

    from thermopile_usb import BDSReader
    reader = BDSReader("test.BDS")
    print(reader.frame_count, reader.resolution)
    frame = reader.get_frame(0)
"""
import sys
import time
from pathlib import Path

from thermopile_usb import USBLiveReader, BDSWriter, dk_to_celsius

DURATION = 10  # seconds
OUTPUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("test.BDS")


def main() -> None:
    print("Connecting to sensor ...")
    reader = USBLiveReader()

    print(f"Recording {DURATION} s to {OUTPUT} ...")
    with BDSWriter(OUTPUT) as writer:
        reader.raw_frame_callback = writer.write_frame
        reader.start()

        t0 = time.time()
        while time.time() - t0 < DURATION:
            time.sleep(1.0)
            elapsed = time.time() - t0

            frame = reader.get_latest_frame()
            if frame is not None:
                rows, cols = frame.shape
                centre = dk_to_celsius(frame[rows // 2, cols // 2])
                print(
                    f"  {elapsed:4.0f} s  |  frames={writer.frames_written:4d}"
                    f"  |  {cols}x{rows}  |  centre={centre:.1f} °C"
                    f"  |  error={reader.error}"
                )
            else:
                print(f"  {elapsed:4.0f} s  |  waiting ...  error={reader.error}")

        # Clear callback before stopping so the writer is not called
        # after close() - stop() joins the background thread.
        reader.raw_frame_callback = None
        reader.stop()

    print(f"\nSaved {writer.frames_written} frames to {OUTPUT}  ({OUTPUT.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
