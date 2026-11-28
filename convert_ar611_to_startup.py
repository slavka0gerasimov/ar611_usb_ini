#!/usr/bin/env python3
"""Convert interactive Huawei AR611 CLI paste into startup.cfg format.

Removes system-view / save / y prompts, folds password confirmations into
`cipher` form, drops view-exit `quit`, keeps a single trailing `return`.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import List


SKIP_EXACT = {
    "system-view",
    "save",
    "save force",
    "y",
    "Y",
}

# Interactive view-exit -> startup section separator
QUIT_TO_HASH = True

# Interactive cleanup lines not present in saved config
SKIP_PREFIXES = (
    "undo snmp-agent usm-user",
)

PASSWORD_CMD_RE = re.compile(
    r"^(?P<indent>\s*)(?P<head>local-user\s+\S+\s+password)\s*$",
    re.IGNORECASE,
)
AUTH_MD5_RE = re.compile(
    r"^(?P<indent>\s*)(?P<head>snmp-agent\s+usm-user\s+v3\s+\S+\s+authentication-mode\s+\S+)\s*$",
    re.IGNORECASE,
)
PRIV_RE = re.compile(
    r"^(?P<indent>\s*)(?P<head>snmp-agent\s+usm-user\s+v3\s+\S+\s+privacy-mode\s+\S+)\s*$",
    re.IGNORECASE,
)


def _is_password_line(line: str) -> bool:
    s = line.strip()
    if not s:
        return False
    # passwords are free text without CLI keywords / section markers
    if s.startswith("#") or s == "return":
        return False
    if " " in s and not s.startswith("$"):
        # allow passwords with spaces? rare; treat spaced lines as commands
        first = s.split()[0].lower()
        cmd_starts = {
            "sysname",
            "ip",
            "vlan",
            "acl",
            "rule",
            "traffic",
            "nat",
            "interface",
            "undo",
            "description",
            "dot1q",
            "statistic",
            "bandwidth",
            "hwtacacs",
            "info-center",
            "bgp",
            "peer",
            "network",
            "router-id",
            "ipv4-family",
            "preference",
            "route-policy",
            "if-match",
            "apply",
            "aaa",
            "authentication-scheme",
            "authorization-scheme",
            "accounting-scheme",
            "local-aaa-user",
            "local-user",
            "domain",
            "password",
            "authentication-profile",
            "ssh",
            "dns",
            "firewall",
            "web",
            "set",
            "user-set",
            "radius-server",
            "pki",
            "ssl",
            "ike",
            "wlan",
            "http",
            "header",
            "snmp-agent",
            "ntp-service",
            "user-interface",
            "clock",
            "return",
            "save",
            "stelnet",
            "lldp",
            "mi-server",
            "ms-channel",
            "free-rule-template",
            "portal-access-profile",
            "dot1x-access-profile",
            "certificate-check",
            "ciphersuite",
            "version",
            "encryption-algorithm",
            "dh",
            "authentication-algorithm",
            "authentication-method",
            "integrity-algorithm",
            "prf",
            "wmm-profile",
            "traffic-profile",
            "security-profile",
            "radio-profile",
            "dhcp",
            "excluded-ip-address",
            "gateway-list",
            "lease",
            "option",
            "name",
            "classifier",
            "queue",
            "remark",
        }
        if first in cmd_starts:
            return False
    return True


def convert(lines: List[str]) -> List[str]:
    out: List[str] = []
    i = 0
    n = len(lines)

    while i < n:
        raw = lines[i].rstrip("\r\n")
        stripped = raw.strip()

        if not stripped:
            # keep blank lines only if useful separators already handled by #
            i += 1
            continue

        if stripped in SKIP_EXACT:
            i += 1
            continue

        if stripped == "quit":
            if QUIT_TO_HASH:
                out.append("#")
            i += 1
            continue

        if any(stripped.lower().startswith(p) for p in SKIP_PREFIXES):
            i += 1
            continue

        # Fold local-user password + confirm
        m = PASSWORD_CMD_RE.match(raw)
        if m and i + 2 < n and _is_password_line(lines[i + 1]) and lines[i + 1].strip() == lines[i + 2].strip():
            pwd = lines[i + 1].strip()
            out.append(f"{m.group('indent')}{m.group('head')} cipher {pwd}")
            i += 3
            continue

        # Fold snmp auth / privacy password prompts
        m = AUTH_MD5_RE.match(raw)
        if m and i + 2 < n and _is_password_line(lines[i + 1]) and lines[i + 1].strip() == lines[i + 2].strip():
            pwd = lines[i + 1].strip()
            out.append(f"{m.group('indent')}{m.group('head')} cipher {pwd}")
            i += 3
            continue

        m = PRIV_RE.match(raw)
        if m and i + 2 < n and _is_password_line(lines[i + 1]) and lines[i + 1].strip() == lines[i + 2].strip():
            pwd = lines[i + 1].strip()
            out.append(f"{m.group('indent')}{m.group('head')} cipher {pwd}")
            i += 3
            continue

        # Skip lone confirmation after commands that already emitted
        if stripped.lower() == "return":
            # defer; add single return at end
            i += 1
            continue

        out.append(raw.rstrip())
        i += 1

    # local-user belongs under aaa in startup format; interactive pastes
    # often quit aaa first, then set local-user in system-view.
    out = _move_local_users_into_aaa(out)

    # Drop trailing empty / hash-only noise, ensure one return
    while out and out[-1].strip() in {"", "#"}:
        out.pop()

    if not out or out[-1].strip().lower() != "return":
        out.append("return")

    # Collapse consecutive `#`
    collapsed: List[str] = []
    for line in out:
        if line.strip() == "#" and collapsed and collapsed[-1].strip() == "#":
            continue
        collapsed.append(line)

    return collapsed


def _move_local_users_into_aaa(lines: List[str]) -> List[str]:
    """If local-user* sits just after aaa's closing #, move it back under aaa."""
    aaa_idxs = [i for i, ln in enumerate(lines) if ln.strip() == "aaa"]
    if not aaa_idxs:
        return lines

    aaa_i = aaa_idxs[-1]
    close_i = None
    for j in range(aaa_i + 1, len(lines)):
        if lines[j].strip() == "#":
            close_i = j
            break
    if close_i is None:
        return lines

    after = lines[close_i + 1 :]
    undo: List[str] = []
    move: List[str] = []
    rest: List[str] = []
    i = 0
    while i < len(after) and after[i].strip().lower().startswith("undo user-password"):
        undo.append(after[i])
        i += 1
    while i < len(after) and after[i].strip().lower().startswith("local-user"):
        ln = after[i]
        move.append(ln if ln.startswith(" ") else " " + ln.lstrip())
        i += 1
    rest = after[i:]
    if not move:
        return lines

    return lines[:close_i] + move + ["#"] + undo + rest


def main(argv: List[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path, help="Interactive CLI config (.txt)")
    p.add_argument("-o", "--output", type=Path, help="Output startup .cfg (default: <input>.startup.cfg)")
    p.add_argument("--stdout", action="store_true", help="Print to stdout instead of writing a file")
    args = p.parse_args(argv)

    text = args.input.read_text(encoding="utf-8", errors="replace")
    # normalize newlines; keep header login multiline intact
    lines = text.splitlines()
    result = convert(lines)
    body = "\n".join(result) + "\n"

    if args.stdout:
        sys.stdout.write(body)
        return 0

    out = args.output
    if out is None:
        out = args.input.with_suffix("").with_name(args.input.stem + ".startup.cfg")
        if args.input.suffix.lower() == ".cfg":
            out = args.input.with_name(args.input.stem + ".startup.cfg")

    out.write_text(body, encoding="utf-8", newline="\n")
    print(f"Wrote {out} ({len(result)} lines)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
