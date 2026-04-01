"""thermopile-usb: Heimann HTPA USB Application Set driver for Linux and Windows.

Public API::

    from thermopile_usb import USBLiveReader, BDSReader, BDSWriter, dk_to_celsius

Supported sensors (auto-detected at runtime):
    8×8d, 16×16d, 32×32d, 60×40d, 84×60d, 80×64d, 120×84d, 160×120d

Linux: install the bundled udev rule before first use::

    sudo cp 99-heimann-htpa.rules /etc/udev/rules.d/
    sudo udevadm control --reload-rules && sudo udevadm trigger

Windows: use Zadig to install the WinUSB driver for VID=0x32A7 / PID=0x0003.
"""
from thermopile_usb.usb_reader import USBLiveReader, dk_to_celsius, VID, PID
from thermopile_usb.readers import BDSReader, BDSWriter

__all__ = ["USBLiveReader", "BDSReader", "BDSWriter", "dk_to_celsius", "VID", "PID"]
