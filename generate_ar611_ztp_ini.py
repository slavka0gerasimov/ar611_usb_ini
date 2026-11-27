#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Generate Huawei AR611 (AR600/AR6100 V300) ZTP intermediate files.

Compatible with Python 3.7+ (Debian 10–13; Debian 13 recommended).
LF (Unix) line endings in generated INI files.

Modes:
  usb         -> usb.ini     (USB-based deployment index; default)
  autoconfig  -> arnet.ini   (network Auto-Config on FTP/TFTP/SFTP)

usb.ini example (AR USB index format):
  BEGIN AR
  [USB CONFIG]
  SN=20261128.011900
  EMS_ONLINE_STATE=NO
  [UPGRADE INFO]
  OPTION=AUTO
  DEVICENUM=1
  [DEVICE1 DESCRIPTION]
  OPTION=OK
  ESN=DEFAULT
  MAC=DEFAULT
  VERSION=V300R022
  DIRECTORY=DEFAULT
  FILENUM=2
  TYPE1=SYSTEM-SOFTWARE
  FILENAME1=AR611W_V300R022C00SPC200.cc
  TYPE2=SYSTEM-CONFIG
  FILENAME2=TO-001.cfg
  END AR
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

if sys.version_info < (3, 7):
    sys.stderr.write("error: Python 3.7+ required (Debian 10+ / Debian 13)\n")
    raise SystemExit(1)

MAC_RE = re.compile(r"^[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}$", re.IGNORECASE)
MAX_USB_DEVICES = 100
MAX_AUTOCONFIG_DEVICES = 1000


@dataclass
class DeviceEntry:
    mac: str = ""
    esn: str = ""
    cfgfile: str = ""
    vrpfile: str = ""
    vrpver: str = ""
    patchfile: str = ""
    licensefile: str = ""
    hostname: str = ""
    directory: str = "DEFAULT"
    option: str = "OK"  # OK | NOK

    def identity(self) -> Tuple[str, str]:
        esn = self.esn.upper() if self.esn.upper() == "DEFAULT" else (self.esn or "DEFAULT")
        if not self.mac or self.mac.upper() == "DEFAULT":
            mac = "DEFAULT"
        else:
            mac = self.mac.lower()
        return esn, mac

    def deployment_files(self) -> List[Tuple[str, str]]:
        """Ordered (TYPE, FILENAME) pairs for USB index."""
        files: List[Tuple[str, str]] = []
        if self.vrpfile:
            files.append(("SYSTEM-SOFTWARE", self.vrpfile))
        if self.cfgfile:
            files.append(("SYSTEM-CONFIG", self.cfgfile))
        if self.patchfile:
            files.append(("SYSTEM-PAT", self.patchfile))
        if self.licensefile:
            files.append(("SYSTEM-LICENSE", self.licensefile))
        return files

    def validate_usb(self, index: int) -> None:
        label = self.hostname or f"device {index}"
        if self.mac and self.mac.upper() != "DEFAULT" and not MAC_RE.match(self.mac):
            raise ValueError(
                f"{label}: MAC must be xxxx-xxxx-xxxx or DEFAULT (got {self.mac!r})"
            )
        if self.option not in ("OK", "NOK"):
            raise ValueError(f"{label}: option must be OK or NOK")
        if not self.vrpver:
            raise ValueError(f"{label}: VERSION/vrpver is mandatory for USB ZTP")
        if self.vrpfile and self.vrpver not in self.vrpfile:
            raise ValueError(
                f"{label}: vrpver {self.vrpver!r} must be contained in "
                f"vrpfile {self.vrpfile!r}"
            )
        if not self.deployment_files():
            raise ValueError(
                f"{label}: need at least one of cfgfile / vrpfile / patchfile / licensefile"
            )
        if not self.directory:
            self.directory = "DEFAULT"

    def validate_autoconfig(self, index: int) -> None:
        label = self.hostname or f"row {index}"
        if not self.mac and not self.esn:
            raise ValueError(f"{label}: need MAC and/or ESN")
        if self.mac and not MAC_RE.match(self.mac):
            raise ValueError(
                f"{label}: MAC must be xxxx-xxxx-xxxx (got {self.mac!r})"
            )
        if not self.cfgfile:
            raise ValueError(f"{label}: cfgfile is mandatory")
        if bool(self.vrpfile) != bool(self.vrpver):
            raise ValueError(
                f"{label}: vrpfile and vrpver must both be set or both empty"
            )
        if self.vrpfile and self.vrpver not in self.vrpfile:
            raise ValueError(
                f"{label}: vrpver {self.vrpver!r} must be contained in "
                f"vrpfile {self.vrpfile!r}"
            )

    def to_arnet_line(self) -> str:
        parts: List[str] = []
        if self.mac:
            parts.append(f"MAC={self.mac.lower()}")
        if self.esn:
            parts.append(f"ESN={self.esn}")
        if self.vrpfile:
            parts.append(f"vrpfile={self.vrpfile}")
            parts.append(f"vrpver={self.vrpver}")
        if self.patchfile:
            parts.append(f"patchfile={self.patchfile}")
        parts.append(f"cfgfile={self.cfgfile}")
        return ";".join(parts) + ";"


def normalize_mac(raw: str) -> str:
    """Accept DEFAULT / 00e0-fc12-3456 / 00:e0:fc:12:34:56 / 00E0FC123456."""
    s = raw.strip()
    if not s:
        return ""
    if s.upper() == "DEFAULT":
        return "DEFAULT"
    hex_only = re.sub(r"[^0-9a-f]", "", s.lower())
    if len(hex_only) != 12:
        raise ValueError(f"invalid MAC: {raw!r}")
    return f"{hex_only[0:4]}-{hex_only[4:8]}-{hex_only[8:12]}"


def _cell(row: dict, *keys: str) -> str:
    for key in keys:
        for candidate in (key, key.lower(), key.upper(), key.capitalize()):
            if candidate in row and row[candidate] is not None:
                value = str(row[candidate]).strip()
                if value:
                    return value
    return ""


def entry_from_mapping(row: dict, defaults: DeviceEntry) -> DeviceEntry:
    mac_raw = _cell(row, "mac", "MAC", "system_mac")
    directory = _cell(row, "directory", "dir", "path") or defaults.directory
    option = (_cell(row, "option") or defaults.option).upper()
    return DeviceEntry(
        mac=normalize_mac(mac_raw) if mac_raw else "",
        esn=_cell(row, "esn", "ESN", "serial") or defaults.esn,
        cfgfile=_cell(row, "cfgfile", "cfg", "config") or defaults.cfgfile,
        vrpfile=_cell(row, "vrpfile", "software", "cc") or defaults.vrpfile,
        vrpver=_cell(row, "vrpver", "version") or defaults.vrpver,
        patchfile=_cell(row, "patchfile", "patch", "pat") or defaults.patchfile,
        licensefile=_cell(row, "licensefile", "license", "lic") or defaults.licensefile,
        hostname=_cell(row, "hostname", "name", "host", "sysname"),
        directory=directory or "DEFAULT",
        option=option or "OK",
    )


def load_csv(path: Path, defaults: DeviceEntry) -> List[DeviceEntry]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        if not reader.fieldnames:
            raise ValueError(f"{path}: empty CSV / missing header")
        return [entry_from_mapping(row, defaults) for row in reader]


def load_xlsx(path: Path, defaults: DeviceEntry, sheet: Optional[str]) -> List[DeviceEntry]:
    try:
        import openpyxl
    except ImportError as exc:
        raise SystemExit(
            "openpyxl is required for Excel input. "
            "Debian: sudo apt install python3-openpyxl  |  pip: pip3 install openpyxl"
        ) from exc

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb[sheet] if sheet else wb[wb.sheetnames[0]]
    rows = ws.iter_rows(values_only=True)
    try:
        header = next(rows)
    except StopIteration as exc:
        raise ValueError(f"{path}: empty sheet") from exc

    keys = [str(c).strip() if c is not None else "" for c in header]
    devices: List[DeviceEntry] = []
    for values in rows:
        if values is None or all(v is None or str(v).strip() == "" for v in values):
            continue
        mapping = {
            keys[i]: values[i] for i in range(min(len(keys), len(values))) if keys[i]
        }
        devices.append(entry_from_mapping(mapping, defaults))
    return devices


def make_sn(value: Optional[str] = None) -> str:
    """USB deployment flag: YYYYMMDD.HHMMSS — change on each redeploy."""
    if value:
        if not re.match(r"^\d{8}\.\d{6}$", value):
            raise ValueError("SN must be YYYYMMDD.HHMMSS (got {!r})".format(value))
        return value
    return datetime.now().strftime("%Y%m%d.%H%M%S")


def write_text_lf(path: Path, text: str) -> None:
    """Write text with Unix LF endings (portable across Python 3.7+ / Windows / Linux)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="ascii", newline="\n") as fh:
        fh.write(text)


def build_usb_ini(
    devices: Sequence[DeviceEntry],
    sn: str,
    ems_online: str = "NO",
) -> str:
    if not devices:
        raise ValueError("no devices to write")
    if len(devices) > MAX_USB_DEVICES:
        raise ValueError(f"USB ZTP limit is {MAX_USB_DEVICES} devices, got {len(devices)}")
    if ems_online not in ("YES", "NO"):
        raise ValueError("EMS_ONLINE_STATE must be YES or NO")

    for i, device in enumerate(devices, start=1):
        device.validate_usb(i)

    lines = [
        "BEGIN AR",
        "[USB CONFIG]",
        f"SN={sn}",
        f"EMS_ONLINE_STATE={ems_online}",
        "[UPGRADE INFO]",
        "OPTION=AUTO",
        f"DEVICENUM={len(devices)}",
    ]

    for i, device in enumerate(devices, start=1):
        esn, mac = device.identity()
        files = device.deployment_files()
        lines.extend(
            [
                f"[DEVICE{i} DESCRIPTION]",
                f"OPTION={device.option}",
                f"ESN={esn}",
                f"MAC={mac}",
                f"VERSION={device.vrpver}",
                f"DIRECTORY={device.directory}",
                f"FILENUM={len(files)}",
            ]
        )
        for n, (ftype, fname) in enumerate(files, start=1):
            lines.append(f"TYPE{n}={ftype}")
            lines.append(f"FILENAME{n}={fname}")

    lines.append("END AR")
    return "\n".join(lines) + "\n"


def build_arnet_ini(devices: Sequence[DeviceEntry]) -> str:
    if not devices:
        raise ValueError("no devices to write")
    if len(devices) > MAX_AUTOCONFIG_DEVICES:
        raise ValueError(
            f"Auto-Config limit is {MAX_AUTOCONFIG_DEVICES} devices, got {len(devices)}"
        )
    lines = []
    for i, device in enumerate(devices, start=1):
        device.validate_autoconfig(i)
        lines.append(device.to_arnet_line())
    return "\n".join(lines) + "\n"


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description=(
            "Generate Huawei AR611 ZTP INI: usb.ini (USB) or arnet.ini (Auto-Config)."
        )
    )
    p.add_argument(
        "--mode",
        choices=("usb", "autoconfig"),
        default="usb",
        help="usb -> usb.ini (default); autoconfig -> arnet.ini",
    )
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument(
        "--csv",
        type=Path,
        help=(
            "CSV columns: mac|esn, cfgfile|vrpfile|patchfile [, vrpver, licensefile, "
            "directory, hostname]"
        ),
    )
    src.add_argument(
        "--xlsx",
        type=Path,
        help="Excel inventory with the same columns as --csv",
    )
    src.add_argument(
        "--device",
        action="append",
        metavar="KEY=VALUE,...",
        help=(
            "Single device, repeatable. Example: "
            "esn=2102...,cfgfile=site01.cfg,vrpfile=AR611.cc,vrpver=V300R022"
        ),
    )
    p.add_argument("--sheet", default=None, help="Excel sheet name (default: first)")
    p.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Output path (default: usb.ini or arnet.ini by mode)",
    )
    p.add_argument(
        "--sn",
        default=None,
        help="USB SN flag YYYYMMDD.HHMMSS (default: now). Change on each redeploy.",
    )
    p.add_argument(
        "--ems-online",
        choices=("YES", "NO"),
        default="NO",
        help="USB EMS_ONLINE_STATE (default: NO)",
    )
    p.add_argument("--cfgfile", default="", help="Default configuration file")
    p.add_argument("--vrpfile", default="", help="Default system software (.cc)")
    p.add_argument("--vrpver", default="", help="Default VERSION / vrpver")
    p.add_argument("--patchfile", default="", help="Default patch (.pat)")
    p.add_argument("--licensefile", default="", help="Default license (.dat)")
    p.add_argument(
        "--directory",
        default="DEFAULT",
        help="USB DIRECTORY for deployment files (DEFAULT = USB root)",
    )
    p.add_argument(
        "--default-esn",
        default="",
        help="Default ESN (use DEFAULT to match all devices)",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Print INI to stdout instead of writing a file",
    )
    return p.parse_args(argv)


def parse_device_arg(raw: str, defaults: DeviceEntry) -> DeviceEntry:
    mapping: dict = {}
    for chunk in raw.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        if "=" not in chunk:
            raise ValueError(f"bad --device fragment {chunk!r}, expected KEY=VALUE")
        key, value = chunk.split("=", 1)
        mapping[key.strip()] = value.strip()
    return entry_from_mapping(mapping, defaults)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    defaults = DeviceEntry(
        esn=args.default_esn,
        cfgfile=args.cfgfile,
        vrpfile=args.vrpfile,
        vrpver=args.vrpver,
        patchfile=args.patchfile,
        licensefile=args.licensefile,
        directory=args.directory or "DEFAULT",
    )

    if args.csv:
        devices = load_csv(args.csv, defaults)
    elif args.xlsx:
        devices = load_xlsx(args.xlsx, defaults, args.sheet)
    else:
        devices = [parse_device_arg(item, defaults) for item in args.device]

    if args.mode == "usb":
        text = build_usb_ini(
            devices,
            sn=make_sn(args.sn),
            ems_online=args.ems_online,
        )
        default_out = Path("usb.ini")
    else:
        text = build_arnet_ini(devices)
        default_out = Path("arnet.ini")

    out = args.output or default_out
    if args.dry_run:
        sys.stdout.write(text)
    else:
        write_text_lf(out, text)
        print(
            "Wrote {} device(s) [{}] -> {}".format(len(devices), args.mode, out)
        )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, OSError) as exc:
        sys.stderr.write("error: {}\n".format(exc))
        raise SystemExit(1)
