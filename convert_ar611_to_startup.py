#!/usr/bin/env python3
"""Convert interactive Huawei AR611 CLI paste into V300R019 startup.cfg.

Target: NetEngine AR600/AR6100 VRP **V300R019** (USB ZTP SYSTEM-CONFIG / vrpcfg).

Differences from interactive paste / newer VRP habits:
  - drop system-view / save / y prompts
  - quit -> # (view close)
  - local-user password -> irreversible-cipher (V300R019 AAA)
  - SNMPv3 USM folded into one USB-restore line with plain-text
  - single trailing return
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional


VRP_TARGET = "V300R019"

SKIP_EXACT = {
    "system-view",
    "save",
    "save force",
    "y",
    "Y",
}

SKIP_PREFIXES = (
    "undo snmp-agent usm-user",
)

PASSWORD_CMD_RE = re.compile(
    r"^(?P<indent>\s*)local-user\s+(?P<user>\S+)\s+password(?:\s+(?:cipher|irreversible-cipher)\s+(?P<pwd>\S+))?\s*$",
    re.IGNORECASE,
)
LOCAL_USER_CIPHER_RE = re.compile(
    r"^(?P<indent>\s*)local-user\s+(?P<user>\S+)\s+password\s+cipher\s+(?P<pwd>\S+)\s*$",
    re.IGNORECASE,
)

SNMP_USER_RE = re.compile(
    r"^(?P<indent>\s*)snmp-agent\s+usm-user\s+v3\s+(?P<user>\S+)\s*$",
    re.IGNORECASE,
)
SNMP_GROUP_RE = re.compile(
    r"^(?P<indent>\s*)snmp-agent\s+usm-user\s+v3\s+(?P<user>\S+)\s+group\s+(?P<group>\S+)\s*$",
    re.IGNORECASE,
)
SNMP_AUTH_RE = re.compile(
    r"^(?P<indent>\s*)snmp-agent\s+usm-user\s+v3\s+(?P<user>\S+)\s+"
    r"authentication-mode\s+(?P<algo>\S+)(?:\s+(?:cipher\s+)?(?P<pwd>\S+))?\s*$",
    re.IGNORECASE,
)
SNMP_PRIV_RE = re.compile(
    r"^(?P<indent>\s*)snmp-agent\s+usm-user\s+v3\s+(?P<user>\S+)\s+"
    r"privacy-mode\s+(?P<algo>\S+)(?:\s+(?:cipher\s+)?(?P<pwd>\S+))?\s*$",
    re.IGNORECASE,
)
SNMP_COMBINED_RE = re.compile(
    r"^(?P<indent>\s*)snmp-agent\s+usm-user\s+v3\s+(?P<user>\S+)\s+(?P<group>\S+)\s+"
    r"authentication-mode\s+(?P<a_algo>\S+)\s+(?P<a_pwd>\S+)\s+"
    r"privacy-mode\s+(?P<p_algo>\S+)\s+(?P<p_pwd>\S+)(?:\s+plain-text)?\s*$",
    re.IGNORECASE,
)


def _is_password_line(line: str) -> bool:
    s = line.strip()
    if not s or s.startswith("#") or s.lower() == "return":
        return False
    if " " in s and not s.startswith("$"):
        first = s.split()[0].lower()
        # Heuristic: CLI keywords are not passwords
        if first in {
            "sysname", "ip", "vlan", "acl", "rule", "traffic", "nat", "interface",
            "undo", "description", "dot1q", "statistic", "bandwidth", "hwtacacs",
            "info-center", "bgp", "peer", "network", "router-id", "ipv4-family",
            "preference", "route-policy", "if-match", "apply", "aaa",
            "authentication-scheme", "authorization-scheme", "accounting-scheme",
            "local-aaa-user", "local-user", "domain", "password",
            "authentication-profile", "ssh", "dns", "firewall", "web", "set",
            "user-set", "radius-server", "pki", "ssl", "ike", "wlan", "http",
            "header", "snmp-agent", "ntp-service", "user-interface", "clock",
            "return", "save", "stelnet", "lldp", "mi-server", "ms-channel",
            "free-rule-template", "portal-access-profile", "dot1x-access-profile",
            "certificate-check", "ciphersuite", "version", "encryption-algorithm",
            "dh", "authentication-algorithm", "authentication-method",
            "integrity-algorithm", "prf", "wmm-profile", "traffic-profile",
            "security-profile", "radio-profile", "dhcp", "excluded-ip-address",
            "gateway-list", "lease", "option", "name", "classifier", "queue",
            "remark", "quit",
        }:
            return False
    return True


def _emit_snmp_user(state: Dict[str, str], indent: str = "") -> Optional[str]:
    """Build V300R019 USB-restore SNMPv3 line when enough fields are known."""
    user = state.get("user")
    group = state.get("group")
    a_algo = state.get("a_algo")
    a_pwd = state.get("a_pwd")
    p_algo = state.get("p_algo")
    p_pwd = state.get("p_pwd")
    if not (user and group and a_algo and a_pwd and p_algo and p_pwd):
        return None
    # USB SYSTEM-CONFIG: plain-text so device derives keys from engine-id
    return (
        f"{indent}snmp-agent usm-user v3 {user} {group} "
        f"authentication-mode {a_algo} {a_pwd} "
        f"privacy-mode {p_algo} {p_pwd} plain-text"
    )


def _flush_snmp(out: List[str], state: Optional[Dict[str, str]]) -> None:
    if not state:
        return
    line = _emit_snmp_user(state, state.get("indent", ""))
    if line:
        out.append(line)
        return
    # Incomplete — fall back to separate V300R019-safe lines
    indent = state.get("indent", "")
    user = state.get("user")
    if not user:
        return
    out.append(f"{indent}snmp-agent usm-user v3 {user}")
    if state.get("group"):
        out.append(f"{indent}snmp-agent usm-user v3 {user} group {state['group']}")
    if state.get("a_algo") and state.get("a_pwd"):
        out.append(
            f"{indent}snmp-agent usm-user v3 {user} "
            f"authentication-mode {state['a_algo']} {state['a_pwd']}"
        )
    if state.get("p_algo") and state.get("p_pwd"):
        out.append(
            f"{indent}snmp-agent usm-user v3 {user} "
            f"privacy-mode {state['p_algo']} {state['p_pwd']}"
        )


def convert(lines: List[str]) -> List[str]:
    out: List[str] = []
    i = 0
    n = len(lines)
    snmp: Optional[Dict[str, str]] = None

    def new_snmp_user(user: str, indent: str) -> None:
        nonlocal snmp
        _flush_snmp(out, snmp)
        snmp = {"user": user, "indent": indent}

    while i < n:
        raw = lines[i].rstrip("\r\n")
        stripped = raw.strip()

        if not stripped:
            i += 1
            continue

        if stripped in SKIP_EXACT:
            i += 1
            continue

        if stripped == "quit":
            _flush_snmp(out, snmp)
            snmp = None
            out.append("#")
            i += 1
            continue

        if any(stripped.lower().startswith(p) for p in SKIP_PREFIXES):
            i += 1
            continue

        if stripped.lower() == "return":
            i += 1
            continue

        # --- local-user password (interactive confirm or already inline) ---
        m = PASSWORD_CMD_RE.match(raw)
        if m:
            pwd = m.group("pwd")
            if not pwd and i + 2 < n and _is_password_line(lines[i + 1]) and lines[i + 1].strip() == lines[i + 2].strip():
                pwd = lines[i + 1].strip()
                i += 3
            elif pwd:
                i += 1
            else:
                out.append(raw.rstrip())
                i += 1
                continue
            # V300R019: irreversible-cipher for AAA local users
            out.append(
                f"{m.group('indent')}local-user {m.group('user')} "
                f"password irreversible-cipher {pwd}"
            )
            continue

        # Normalize password cipher -> irreversible-cipher if regex above missed
        m = LOCAL_USER_CIPHER_RE.match(raw)
        if m:
            out.append(
                f"{m.group('indent')}local-user {m.group('user')} "
                f"password irreversible-cipher {m.group('pwd')}"
            )
            i += 1
            continue

        # --- SNMPv3 USM (fold for USB plain-text restore) ---
        m = SNMP_COMBINED_RE.match(raw)
        if m:
            _flush_snmp(out, snmp)
            snmp = None
            out.append(
                f"{m.group('indent')}snmp-agent usm-user v3 {m.group('user')} {m.group('group')} "
                f"authentication-mode {m.group('a_algo')} {m.group('a_pwd')} "
                f"privacy-mode {m.group('p_algo')} {m.group('p_pwd')} plain-text"
            )
            i += 1
            continue

        m = SNMP_GROUP_RE.match(raw)
        if m:
            if not snmp or snmp.get("user") != m.group("user"):
                new_snmp_user(m.group("user"), m.group("indent"))
            assert snmp is not None
            snmp["group"] = m.group("group")
            snmp["indent"] = m.group("indent")
            i += 1
            continue

        m = SNMP_AUTH_RE.match(raw)
        if m:
            if not snmp or snmp.get("user") != m.group("user"):
                new_snmp_user(m.group("user"), m.group("indent"))
            assert snmp is not None
            snmp["a_algo"] = m.group("algo")
            snmp["indent"] = m.group("indent")
            pwd = m.group("pwd")
            if pwd and pwd.lower() != "cipher":
                snmp["a_pwd"] = pwd
                i += 1
            elif i + 2 < n and _is_password_line(lines[i + 1]) and lines[i + 1].strip() == lines[i + 2].strip():
                snmp["a_pwd"] = lines[i + 1].strip()
                i += 3
            else:
                i += 1
            # flush if complete
            line = _emit_snmp_user(snmp, snmp.get("indent", ""))
            if line:
                out.append(line)
                snmp = None
            continue

        m = SNMP_PRIV_RE.match(raw)
        if m:
            if not snmp or snmp.get("user") != m.group("user"):
                new_snmp_user(m.group("user"), m.group("indent"))
            assert snmp is not None
            snmp["p_algo"] = m.group("algo")
            snmp["indent"] = m.group("indent")
            pwd = m.group("pwd")
            if pwd and pwd.lower() != "cipher":
                snmp["p_pwd"] = pwd
                i += 1
            elif i + 2 < n and _is_password_line(lines[i + 1]) and lines[i + 1].strip() == lines[i + 2].strip():
                snmp["p_pwd"] = lines[i + 1].strip()
                i += 3
            else:
                i += 1
            line = _emit_snmp_user(snmp, snmp.get("indent", ""))
            if line:
                out.append(line)
                snmp = None
            continue

        m = SNMP_USER_RE.match(raw)
        if m:
            new_snmp_user(m.group("user"), m.group("indent"))
            i += 1
            continue

        # Leaving snmp block on unrelated command
        if snmp and not stripped.lower().startswith("snmp-agent"):
            _flush_snmp(out, snmp)
            snmp = None

        out.append(raw.rstrip())
        i += 1

    _flush_snmp(out, snmp)

    out = _move_local_users_into_aaa(out)

    while out and out[-1].strip() in {"", "#"}:
        out.pop()

    if not out or out[-1].strip().lower() != "return":
        out.append("return")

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


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(
        description="Convert AR611 interactive CLI to V300R019 startup.cfg (USB ZTP)."
    )
    p.add_argument("input", type=Path, help="Interactive CLI config (.txt)")
    p.add_argument("-o", "--output", type=Path, help="Output startup .cfg")
    p.add_argument("--stdout", action="store_true", help="Print to stdout")
    p.add_argument(
        "--vrp",
        default=VRP_TARGET,
        help="Target VRP (only V300R019 supported; default: %(default)s)",
    )
    args = p.parse_args(argv)

    vrp = args.vrp.strip().upper().replace(" ", "")
    if vrp not in {VRP_TARGET, "V300R019C00", "V300R019C10", "V300R019C11", "V300R019C13"}:
        if not vrp.startswith("V300R019"):
            print(
                f"error: converter targets {VRP_TARGET}; got --vrp {args.vrp!r}",
                file=sys.stderr,
            )
            return 2

    text = args.input.read_text(encoding="utf-8", errors="replace")
    result = convert(text.splitlines())
    body = "\n".join(result) + "\n"

    if args.stdout:
        sys.stdout.write(body)
        return 0

    out = args.output
    if out is None:
        out = args.input.with_name(args.input.stem + ".startup.cfg")

    out.write_text(body, encoding="utf-8", newline="\n")
    print(f"Wrote {out} ({len(result)} lines, target {VRP_TARGET})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
