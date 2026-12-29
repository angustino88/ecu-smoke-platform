"""Finds what is connected to this PC, so that nobody has to look up numbers for a bench file."""

import warnings
from collections.abc import Callable, Iterator, Mapping, Sequence
from typing import Any

type Found = Iterator[tuple[str, str]]  # its name, and its settings in the bench file


def _can() -> Found:
    import can

    found: Sequence[Mapping[str, Any]] = can.detect_available_configs(interfaces=["vector"])
    for config in found:
        channel = config["vector_channel_config"]
        fd = ", CAN FD" if config["supports_fd"] else ""
        yield (
            f"{channel.name}{fd}",
            f"interface: vector, channel: {config['channel']}, "
            f"options: {{serial: {config['serial']}}}",
        )


def _serial() -> Found:
    from serial.tools import list_ports

    for port in list_ports.comports():
        # In quotes, because some have only digits
        usb = f'usb_serial: "{port.serial_number}"'
        place = usb if port.serial_number else f"port: {port.device}"
        yield f"{port.device}, {port.description}", place


def _visa() -> Found:
    import pyvisa

    for address in pyvisa.ResourceManager("@py").list_resources():
        if not address.startswith("ASRL"):  # already in the list of the serial ports
            yield "SCPI device", f"address: {address}"


_KINDS: dict[str, Callable[[], Found]] = {
    "CAN interfaces of Vector": _can,
    "Serial ports": _serial,
    "SCPI devices": _visa,
}


def scan() -> dict[str, list[tuple[str, str]]]:
    """Asks the drivers of this PC. Nothing is opened or switched."""
    result = {}
    for kind, find in _KINDS.items():
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")  # of optional packages for the search
                result[kind] = list(find())
        except Exception as error:  # a missing driver must not hide the other devices
            result[kind] = [("cannot be searched", str(error))]
    return result
