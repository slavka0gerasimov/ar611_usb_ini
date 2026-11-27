#!/usr/bin/env python3
"""
Generate Huawei AR611 (AR600/AR6100 V300) Auto-Config intermediate file arnet.ini.

Format (one device per line):
  MAC=xxxx-xxxx-xxxx;ESN=...;vrpfile=...cc;vrpver=V300R0xx;patchfile=...pat;cfgfile=...cfg;

Rules (Huawei Auto-Config):
  - MAC and/or ESN required (at least one)
  - cfgfile mandatory
  - vrpfile + vrpver optional, but must be set together; vrpver must appear in vrpfile name
  - patchfile optional
  - max 1000 devices
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional, Sequence


MAC_RE = re.compile(r"^[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}$", re.IGNORECASE)
MAX_DEVICES = 1000


@dataclass
class DeviceEntry:
    mac: str = ""
    esn: str = ""
    cfgfile: str = ""
    vrpfile: str = ""
    vrpver: str = ""
    patchfile: str = ""
    hostname: str = ""

    def validate(self, index: int) -> None:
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

    def to_ini_line(self) -> str:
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
    """Accept 00e0-fc12-3456 / 00:e0:fc:12:34:56 / 00e0.fc12.3456 / 00E0FC123456."""
    s = raw.strip().lower().replace(" ", "")
    if not s:
        return ""
    hex_only = re.sub(r"[^0-9a-f]", "", s)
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
    return DeviceEntry(
        mac=normalize_mac(mac_raw) if mac_raw else "",
        esn=_cell(row, "esn", "ESN", "serial"),
        cfgfile=_cell(row, "cfgfile", "cfg", "config") or defaults.cfgfile,
        vrpfile=_cell(row, "vrpfile", "software", "cc") or defaults.vrpfile,
        vrpver=_cell(row, "vrpver", "version") or defaults.vrpver,
        patchfile=_cell(row, "patchfile", "patch", "pat") or defaults.patchfile,
        hostname=_cell(row, "hostname", "name", "host", "sysname"),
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
            "openpyxl is required for Excel input. Install: pip install openpyxl"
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


def build_ini(devices: Sequence[DeviceEntry]) -> str:
    if not devices:
        raise ValueError("no devices to write")
    if len(devices) > MAX_DEVICES:
        raise ValueError(f"Huawei limit is {MAX_DEVICES} devices, got {len(devices)}")
    lines = []
    for i, device in enumerate(devices, start=1):
        device.validate(i)
        comment = f"# {device.hostname}" if device.hostname else None
        # Huawei docs show no comments; keep optional hostname as trailing remark
        # only in a separate comment line that devices ignore if present on server
        # — safer: do not write comments into arnet.ini
        _ = comment
        lines.append(device.to_ini_line())
    return "\n".join(lines) + "\n"


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description=(
            "Generate arnet.ini for Huawei AR611 Auto-Config / ZTP "
            "(intermediate file on FTP/TFTP/SFTP)."
        )
    )
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument(
        "--csv",
        type=Path,
        help="CSV with columns: mac|esn, cfgfile [, vrpfile, vrpver, patchfile, hostname]",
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
            "mac=00e0-fc12-3456,esn=2102...,cfgfile=site01.cfg"
        ),
    )
    p.add_argument("--sheet", default=None, help="Excel sheet name (default: first)")
    p.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("arnet.ini"),
        help="Output path (default: arnet.ini)",
    )
    p.add_argument("--cfgfile", default="", help="Default cfgfile for all devices")
    p.add_argument("--vrpfile", default="", help="Default system software (.cc)")
    p.add_argument("--vrpver", default="", help="Default VRP version (must be in vrpfile)")
    p.add_argument("--patchfile", default="", help="Default patch (.pat)")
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
        cfgfile=args.cfgfile,
        vrpfile=args.vrpfile,
        vrpver=args.vrpver,
        patchfile=args.patchfile,
    )

    if args.csv:
        devices = load_csv(args.csv, defaults)
    elif args.xlsx:
        devices = load_xlsx(args.xlsx, defaults, args.sheet)
    else:
        devices = [parse_device_arg(item, defaults) for item in args.device]

    text = build_ini(devices)
    if args.dry_run:
        sys.stdout.write(text)
    else:
        args.output.write_text(text, encoding="ascii", newline="\n")
        print(f"Wrote {len(devices)} device(s) -> {args.output}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1)
