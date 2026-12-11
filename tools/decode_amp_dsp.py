#!/usr/bin/env python3
"""Amp DSP protocol decoder/encoder/describer for the Subaru Gen6 head-unit
<-> amplifier I2C3 400 kHz link (usr/bin/RoutingAdapterAMP).

Single stdlib-only tool.  Modes:

    decode_amp_dsp.py --selftest          run the assert-based test groups
    decode_amp_dsp.py decode   FILE       raw capture  -> annotated transactions
    decode_amp_dsp.py encode   W|R ...    logical ops  -> wire bytes (no args: stdin)
    decode_amp_dsp.py describe W|R ...    logical ops  -> meaning

Capture grammar (one transaction per line; INFERRED until a real bus capture
exists -- see "Evidence" below):

    W <sl8> <reg8> <byte>...      write to slave sl8 at wire register reg8
    R <sl8> <reg8> <byte>...      read request + echoed payload
    R <sl8> <reg8>                read request alone

Bytes are hex with an optional 0x prefix, comma- or whitespace-separated;
`#` and `//` start a comment; an optional leading timestamp token is skipped.
`<sl8>` is the **8-bit** slave byte the firmware folds into the checksum
(0x22/0x23 primary, 0x74/0x75 secondary for address set A).  On an `R` line it
is the slave the transaction is attributed to; `decode` folds the printed
request byte with its write half (`sl & 0xfe`) because the read backend
addresses the request to the slave's write byte and reads the echo from the
read byte.  A capture that
carries 7-bit addresses instead is ambiguous between a slave's write and read
byte (0x22 and 0x23 both >> 1 to 0x11), so it needs the direction bit to
expand -- left as a parser change for whenever a real sample shows up.

Evidence
--------
ESTABLISHED (byte-level facts from the shipped usr/bin/RoutingAdapterAMP
binary; the protocol write-up is docs/runtime-protocols.md):
  * logical register x2 on the wire; read requests OR in 0x80.
  * slave pairs by address set: A = 0x22/0x23 + 0x74/0x75 (7-bit 0x11 + 0x3a),
    B = 0x24/0x25 + 0x64/0x65 (7-bit 0x12 + 0x32); registers 0xa/0xb select
    the secondary pair.
  * checksum fold over the 256-byte substitution table T:
      chk0  = T[d0 ^ T[wr ^ T[sl]]]
      chki  = T[T[wr] ^ d_i]        for every i >= 1      (fold window {wr,d_i})
    where T = the substitution table.  The {wr,d_i} window is exactly the pair
    the write loop just emitted; the previous checksum byte sits one slot
    below the window and never enters the fold, so no chain exists.  Read
    request byte = T[req ^ T[sl]].
  * readback echo is {value, T[value]} pairs; a broken twin returns -4.
  * write payload length = 3n-1 for n >= 1 registers, 0 for n = 0.
  * 21 BOFFKEEP_RAA_* backup properties with names, counts, defaults and
    min/max, from a contiguous table (stride 0x38: [+0x00] data ptr, [+0x08]
    cnt, [+0x10] inline name, [+0x30] default, [+0x31] min, [+0x32] max);
    a backup walker steps 0x15 entries.
  * the table is structurally T[x] = Tr(x&0xF) ^ ((Tr(x>>4)<<4)&0xFF) ^
    C[(x>>4)>>2] with Tr(v)=v^(v<<1)^(v<<2) and C=[0,7,9,14]; asserted over
    all 256 entries in t1_constants.
  * OPC whitelist {01,11,20,21,31,40,50}, volume ceiling 0x26, mute targets
    0x10/0x20/0x40/0x80, frames <= 136 B (sendCustomCommand).
  * frame shapes + the Sbp/Stp register maps (docs/runtime-protocols.md
    §1.4-1.5): 01/11/20/21 serialise to [opc, p2, p3]; 31 =
    [0x31, 0x10, n, (reg16, val16) x n], byte1 hardcoded 0x10; 40/50 =
    [opc, 0] or [opc, n, reg16, val16]; the register tables live in the
    SBP_REGS/STP_REGS constants below.

INFERRED (not yet seen on a bus):
  * the transaction-level byte assembly above -- what a logic analyser sees on
    /dev/i2c3 versus the QNX 16-byte i2c-mid devctl header, which is
    driver-internal and deliberately not decoded here.
  * the capture grammar itself: no i2c3 capture exists in the repo yet, so the
    vectors below are synthetic.  The self-test proves encode/decode identity
    and the table formula, **not car ground truth**.

Naming honesty: describe() prints only names the binary itself carries --
the sendCustomCommand OPC frame shapes and the convSbpData/convStpData
register maps (SBP_REGS/STP_REGS, single-byte writes only).  An unrecognised
op prints as `write log=0xNN dat=...` -- nothing is invented.  The 21
BOFFKEEP_RAA_* kinds are backup properties whose strings are referenced only
by the backup walkers, so the kind<->soundKind binding is unproven and no
BOFFKEEP name is printed -- BK is embedded as the recovered table and
asserted in t1.
"""

from __future__ import annotations

import re
import sys
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from typing import NamedTuple

# --------------------------------------------------------------------------
# Protocol tables
# --------------------------------------------------------------------------

# The 256-byte substitution table T, verbatim from the binary.
SUBST = (
    0x00, 0x07, 0x0e, 0x09, 0x1c, 0x1b, 0x12, 0x15,
    0x38, 0x3f, 0x36, 0x31, 0x24, 0x23, 0x2a, 0x2d,
    0x70, 0x77, 0x7e, 0x79, 0x6c, 0x6b, 0x62, 0x65,
    0x48, 0x4f, 0x46, 0x41, 0x54, 0x53, 0x5a, 0x5d,
    0xe0, 0xe7, 0xee, 0xe9, 0xfc, 0xfb, 0xf2, 0xf5,
    0xd8, 0xdf, 0xd6, 0xd1, 0xc4, 0xc3, 0xca, 0xcd,
    0x90, 0x97, 0x9e, 0x99, 0x8c, 0x8b, 0x82, 0x85,
    0xa8, 0xaf, 0xa6, 0xa1, 0xb4, 0xb3, 0xba, 0xbd,
    0xc7, 0xc0, 0xc9, 0xce, 0xdb, 0xdc, 0xd5, 0xd2,
    0xff, 0xf8, 0xf1, 0xf6, 0xe3, 0xe4, 0xed, 0xea,
    0xb7, 0xb0, 0xb9, 0xbe, 0xab, 0xac, 0xa5, 0xa2,
    0x8f, 0x88, 0x81, 0x86, 0x93, 0x94, 0x9d, 0x9a,
    0x27, 0x20, 0x29, 0x2e, 0x3b, 0x3c, 0x35, 0x32,
    0x1f, 0x18, 0x11, 0x16, 0x03, 0x04, 0x0d, 0x0a,
    0x57, 0x50, 0x59, 0x5e, 0x4b, 0x4c, 0x45, 0x42,
    0x6f, 0x68, 0x61, 0x66, 0x73, 0x74, 0x7d, 0x7a,
    0x89, 0x8e, 0x87, 0x80, 0x95, 0x92, 0x9b, 0x9c,
    0xb1, 0xb6, 0xbf, 0xb8, 0xad, 0xaa, 0xa3, 0xa4,
    0xf9, 0xfe, 0xf7, 0xf0, 0xe5, 0xe2, 0xeb, 0xec,
    0xc1, 0xc6, 0xcf, 0xc8, 0xdd, 0xda, 0xd3, 0xd4,
    0x69, 0x6e, 0x67, 0x60, 0x75, 0x72, 0x7b, 0x7c,
    0x51, 0x56, 0x5f, 0x58, 0x4d, 0x4a, 0x43, 0x44,
    0x19, 0x1e, 0x17, 0x10, 0x05, 0x02, 0x0b, 0x0c,
    0x21, 0x26, 0x2f, 0x28, 0x3d, 0x3a, 0x33, 0x34,
    0x4e, 0x49, 0x40, 0x47, 0x52, 0x55, 0x5c, 0x5b,
    0x76, 0x71, 0x78, 0x7f, 0x6a, 0x6d, 0x64, 0x63,
    0x3e, 0x39, 0x30, 0x37, 0x22, 0x25, 0x2c, 0x2b,
    0x06, 0x01, 0x08, 0x0f, 0x1a, 0x1d, 0x14, 0x13,
    0xae, 0xa9, 0xa0, 0xa7, 0xb2, 0xb5, 0xbc, 0xbb,
    0x96, 0x91, 0x98, 0x9f, 0x8a, 0x8d, 0x84, 0x83,
    0xde, 0xd9, 0xd0, 0xd7, 0xc2, 0xc5, 0xcc, 0xcb,
    0xe6, 0xe1, 0xe8, 0xef, 0xfa, 0xfd, 0xf4, 0xf3,
)

# Slave address bytes, by the cfg bit 0x20 address set.
# 8-bit form: low bit = write(0)/read(1).  Registers 0xa/0xb use the
# secondary pair.
SLAVE_SETS = {
    "a": (0x22, 0x23, 0x74, 0x75),   # 7-bit 0x11 (primary) + 0x3a (secondary)
    "b": (0x24, 0x25, 0x64, 0x65),   # 7-bit 0x12 (primary) + 0x32 (secondary)
}
SLAVE_PRIMARY = {"a": (0x22, 0x23), "b": (0x24, 0x25)}
SLAVE_SECONDARY = {"a": (0x74, 0x75), "b": (0x64, 0x65)}

# BOFFKEEP backup properties, stride 0x38, kind order; recovered from the
# binary's contiguous backup table.  [+0x08] cnt, [+0x10] inline name,
# [+0x30/31/32] signed default/min/max.
BK = (
    {"name": "volume", "cnt": 10, "default": 15, "min": 0, "max": 38},
    {"name": "mute", "cnt": 1, "default": 0, "min": 0, "max": 1},
    {"name": "balance", "cnt": 1, "default": 0, "min": -9, "max": 9},
    {"name": "fader", "cnt": 1, "default": 0, "min": -9, "max": 9},
    {"name": "bass", "cnt": 1, "default": 0, "min": -9, "max": 9},
    {"name": "middle", "cnt": 1, "default": 0, "min": -9, "max": 9},
    {"name": "treble", "cnt": 1, "default": 0, "min": -9, "max": 9},
    {"name": "dbe", "cnt": 1, "default": 0, "min": 0, "max": 4},
    {"name": "sr", "cnt": 1, "default": 1, "min": 0, "max": 1},
    {"name": "vb", "cnt": 1, "default": 0, "min": 0, "max": 3},
    {"name": "viclr", "cnt": 1, "default": 0, "min": -9, "max": 9},
    {"name": "vicfr", "cnt": 1, "default": 0, "min": -9, "max": 9},
    {"name": "vse", "cnt": 1, "default": 0, "min": 0, "max": 3},
    {"name": "svc", "cnt": 1, "default": 2, "min": 0, "max": 3},
    {"name": "att", "cnt": 1, "default": 2, "min": 0, "max": 3},
    {"name": "aux", "cnt": 1, "default": 0, "min": -6, "max": 6},
    {"name": "hftxvol", "cnt": 1, "default": 0, "min": -6, "max": 6},
    {"name": "lavm", "cnt": 1, "default": 1, "min": 0, "max": 1},
    {"name": "surround", "cnt": 1, "default": 0, "min": 0, "max": 1},
    {"name": "iccvol", "cnt": 1, "default": 0, "min": 0, "max": 2},
    {"name": "profile", "cnt": 5, "default": 19, "min": 0, "max": 38},
)
# Recovered with BK from the binary's backup table; printed nowhere (the kind<->soundKind
# binding is unproven -- naming honesty); t1 asserts it as recovered evidence.
KIND_NAMES = [e["name"] for e in BK]

# Logical OPC command bytes (sendCustomCommand whitelist).
OPC_NAMES = {
    0x01: "connect",
    0x11: "disconnect",
    0x20: "volume",
    0x21: "mute",
    0x31: "type-properties",
    0x40: "volume-memory",
    0x50: "base-properties",
}
VOL_MAX = 0x26
MUTE_TARGETS = (0x10, 0x20, 0x40, 0x80)

# Plain-register-write names, from raadcmd_convSbpData and
# raadcmd_convStpData:  reg -> (type label, lo, hi, note).
# Sbp reg7's wire value is the sbp value ^3; reg9/reg10 pass 0xff80 through.
# Sbp upper-bound violations error in the firmware (only reg9/10 clamp);
# stp types 0..2 clamp to -9..+9.  Stp types 3..11 map to regs
# 0x81/0x82/0x101..0x107 -- above the 0x7f logreg ceiling -- so they ride
# inside 0x31/0x50 frames and are not listed here.
SBP_REGS = {
    0x4: ("0x80", 0, 10, ""),
    0x6: ("0xf", 0, 5, ""),
    0x7: ("0x11", 0, 3, "val^3"),
    0x8: ("0xd", 0, 3, ""),
    0x9: ("0xe", -6, 6, "0xff80 pass-through"),
    0xA: ("0x10/0x18", -6, 6, "0xff80 pass-through"),
    0xB: ("0x82", 0, 2, ""),
    0xC: ("0x81", 0, 1, ""),
}
STP_REGS = {0x1: ("0", -9, 9, ""), 0x2: ("1", -9, 9, ""), 0x3: ("2", -9, 9, "")}


# --------------------------------------------------------------------------
# Checksum primitives
# --------------------------------------------------------------------------


class ChkError(Exception):
    """A checksum or echo-verify byte did not match the table fold."""


def fold(bs):
    """Running table fold: acc = 0; for b in bs: acc = SUBST[acc ^ b]."""
    acc = 0
    for b in bs:
        acc = SUBST[acc ^ b]
    return acc


def chk_c0(sl, wr, d0):
    """Checksum of the first data byte.

    Nested fold, not a flat one: T[d0 ^ T[wr ^ T[sl]]] -- the slave byte and
    the wire register are folded *under* d0 rather than chained through it.
    """
    return SUBST[d0 ^ SUBST[wr ^ SUBST[sl]]]


def chk_c1(wr, d):
    """Checksum of every data byte i>=1; fold window is {wr, d_i}.

    The write loop's fold window is exactly the (wr, d_i) pair it just
    emitted: the previous checksum byte sits one slot below the window and
    never enters the fold, so no chain exists.  (Below the 0x3fd staged
    flush the window never widens.)
    """
    return fold((wr, d))


def read_req_byte(sl, wr_or):
    """Single-byte read request."""
    return SUBST[wr_or ^ SUBST[sl]]


# --------------------------------------------------------------------------
# Encode: logical op -> wire bytes
# --------------------------------------------------------------------------


def _check(sl, logreg, wr, limit):
    if not 0 <= sl <= 0xFF:
        raise ValueError("slave byte 0x%02x out of range" % sl)
    if wr > limit:
        raise ValueError(
            "logical register 0x%02x overflows the wire register byte "
            "(0x%02x > 0x%02x)" % (logreg, wr, limit))


def encode_write(sl, logreg, data):
    """Wire data phase of a logical-register write.

    Layout: `[d0, chk0]` then `(wr, di, chki)` triples for i >= 1, so the
    payload is `3n-1` bytes for n >= 1 data bytes and empty for n = 0.
    `wr` is the *wire* register (logical x2); the write path never sets bit 7.
    """
    wr = logreg * 2
    _check(sl, logreg, wr, 0xFF)
    if not data:
        return b""
    out = bytearray([data[0], chk_c0(sl, wr, data[0])])
    # shortcut: no mid-buffer flush for long writes -- the write primitive flushes at
    # 0x3fd bytes but the largest known frame is 136 B (sendCustomCommand);
    # upgrade if a real capture shows a multi-line write.  (Past a flush the
    # fold window widens to {sl, wr, d_i} -- unreachable below 0x3fd.)
    for i in range(1, len(data)):
        out += bytes([wr, data[i], chk_c1(wr, data[i])])
    return bytes(out)


def encode_read_req(sl, logreg):
    """The single read-request byte for a logical register.

    Bit 7 of the wire register belongs to the read flag, so a read is limited
    to logical registers 0x00..0x3f.
    """
    _check(sl, logreg, logreg * 2, 0x7F)
    return bytes([read_req_byte(sl, (logreg * 2) | 0x80)])


# --------------------------------------------------------------------------
# Decode: wire bytes -> logical op, with verification
# --------------------------------------------------------------------------


def decode_write(sl, wr, payload):
    """Undo `encode_write`: verify every checksum, return (logical reg, data).

    `wr` is the wire register as it appeared on the bus.  Raises ChkError on a
    bad checksum, a register repeat that disagrees with `wr`, or a payload
    length that is not `3n-1`.
    """
    if not payload:
        return wr >> 1, b""
    if (len(payload) - 2) % 3:
        raise ChkError("write payload length %d is not 3n-1" % len(payload))
    d0, chk0 = payload[0], payload[1]
    want = chk_c0(sl, wr, d0)
    if chk0 != want:
        raise ChkError("byte 1: checksum %02x != %02x" % (chk0, want))
    data = bytearray([d0])
    for j in range(2, len(payload), 3):
        reg, d, chk = payload[j], payload[j + 1], payload[j + 2]
        if reg != wr:
            raise ChkError("byte %d: register repeat %02x != %02x" % (j, reg, wr))
        want = chk_c1(wr, d)
        if chk != want:
            raise ChkError("byte %d: checksum %02x != %02x" % (j + 2, chk, want))
        data.append(d)
    return wr >> 1, bytes(data)


def decode_echo(payload):
    """Undo the readback echo: keep the values, verify each `{v, SUBST[v]}` twin."""
    if len(payload) % 2:
        raise ChkError("echo payload length %d is odd" % len(payload))
    out = bytearray()
    for j in range(0, len(payload), 2):
        v, twin = payload[j], payload[j + 1]
        if twin != SUBST[v]:
            raise ChkError("echo pair %d: %02x != SUBST[%02x] = %02x"
                           % (j // 2, twin, v, SUBST[v]))
        out.append(v)
    return bytes(out)


# --------------------------------------------------------------------------
# Capture parsing and the decode CLI
# --------------------------------------------------------------------------

Transaction = NamedTuple(
    "Transaction", [("dir", str), ("sl", int), ("reg", int), ("payload", bytes)])

_HEXBYTE = re.compile(r"(?:0x)?([0-9a-fA-F]{2})\Z")
_COMMENT = re.compile(r"#|//")


def _s8(b):
    return b - 0x100 if b > 0x7F else b


def _s16(bs, off):
    v = (bs[off] << 8) | bs[off + 1]
    return v - 0x10000 if v >= 0x8000 else v


def describe_op(dir_, sl, logreg, data):
    """One logical operation, named where the binary names it, else bare hex.

    Frame shapes are RaadWrp_sendCustomCommand's (docs/runtime-protocols.md
    §1.4): 0x01/0x11/0x20/0x21 serialise to [opc, p2, p3];
    0x31 to [opc, 0x10, n, (reg16, val16) x n] with n <= 16; 0x40/0x50 to
    [opc, 0] or [opc, n, reg16, val16].  Register names/ranges are
    raadcmd_convSbpData / raadcmd_convStpData (§1.5).  A shape that does not
    match exactly falls through to bare hex -- a wrong name is worse than no
    name.
    """
    if dir_ == "R":
        return "read request log=0x%02x → req byte 0x%02x" % (
            logreg, read_req_byte(sl, (logreg << 1) | 0x80))
    opc = data[0] if data else None
    if opc in (0x01, 0x11) and len(data) == 3:
        return OPC_NAMES[opc]  # connect / disconnect; p2/p3 are mode bytes
    if opc == 0x40 and len(data) == 2:
        return "volume-memory"
    if opc == 0x50 and len(data) == 2:
        return "base-properties (none)"
    if opc == 0x20 and len(data) == 3:
        out = "volume %d/%d" % (data[2], VOL_MAX)
        if data[2] > VOL_MAX:  # RaadCmd_setVolume clamps to 0x26
            out += ", > max %d, clamps" % VOL_MAX
        if data[1]:
            out += ", target 0x%02x" % data[1]
        return out
    if opc == 0x21 and len(data) == 3:
        out = "mute %s, target 0x%02x" % ("on" if data[2] else "off", data[1])
        if data[1] not in MUTE_TARGETS:
            out += ", expected one of 0x10/0x20/0x40/0x80"
        return out
    if opc == 0x31 and len(data) >= 3 and data[1] == 0x10 \
            and len(data) == 3 + 4 * data[2]:
        if not data[2]:
            return "type-properties (none)"
        props = ", ".join("id=0x%x val=%+d" % (
            (data[3 + 4 * i] << 8) | data[4 + 4 * i], _s16(data, 5 + 4 * i))
            for i in range(data[2]))
        return "type-properties: %s" % props
    if opc in (0x40, 0x50) and len(data) == 6:
        name = "volume-memory" if opc == 0x40 else "base-property"
        return "%s reg=0x%04x val=%+d" % (name, (data[2] << 8) | data[3], _s16(data, 4))
    if len(data) == 1:
        for regs, kind in ((SBP_REGS, "sbp"), (STP_REGS, "stp")):
            if logreg in regs:
                label, lo, hi, note = regs[logreg]
                val = _s8(data[0])
                out = "%s reg%d (%s) = %+d: %d..%d" % (kind, logreg, label, val, lo, hi)
                if note:
                    out += ", %s" % note
                if not lo <= val <= hi:
                    out += ", out of range"
                return out
    return "write log=0x%02x dat=%s" % (logreg, _hex(data))


def _byte(tok, where):
    m = _HEXBYTE.match(tok)
    if not m:
        raise ValueError("%s: %r is not a hex byte" % (where, tok))
    return int(m.group(1), 16)


def parse_capture(text):
    """Parse a capture into Transactions; raise ValueError naming the bad line."""
    out = []
    for lineno, raw in enumerate(text.splitlines(), 1):
        where = "line %d" % lineno
        toks = _COMMENT.split(raw, 1)[0].replace(",", " ").split()
        if not toks:
            continue
        # A leading non-direction token (a logic-analyser timestamp) is skipped.
        if len(toks) >= 2 and toks[1].upper() in ("W", "R"):
            toks = toks[1:]
        direction = toks[0].upper()
        if direction not in ("W", "R"):
            raise ValueError("%s: expected W or R, got %r" % (where, toks[0]))
        if len(toks) < 3:
            raise ValueError("%s: need direction, slave and register" % where)
        out.append(Transaction(
            direction, _byte(toks[1], where), _byte(toks[2], where),
            bytes(_byte(t, where) for t in toks[3:])))
    return out


def _slave_tag(sl):
    for name in sorted(SLAVE_SETS):
        if sl in SLAVE_PRIMARY[name]:
            return "%s:prim,%s" % (name, "w" if sl % 2 == 0 else "r")
        if sl in SLAVE_SECONDARY[name]:
            return "%s:sec,%s" % (name, "w" if sl % 2 == 0 else "r")
    return None


def _hex(bs):
    return " ".join("%02x" % b for b in bs) or "-"


def format_transaction(txn):
    """One annotated line per transaction; unrecognised slaves print `(?)`."""
    tag = _slave_tag(txn.sl)
    slv = "slv=0x%02x(%s)" % (txn.sl, tag) if tag else "slv=0x%02x(?)" % txn.sl
    if txn.dir == "W":
        head = "%s %s reg=0x%02x (log 0x%02x)" % (txn.dir, slv, txn.reg, txn.reg >> 1)
        try:
            _, data = decode_write(txn.sl, txn.reg, txn.payload)
        except ChkError as exc:
            return "%s dat=%s chk=FAIL: %s" % (head, _hex(txn.payload), exc)
        note = describe_op("W", txn.sl, txn.reg >> 1, data)
        arrow = "" if note.startswith("write log=") else " → %s" % note
        return "%s dat=%s chk=OK%s" % (head, _hex(data), arrow)
    head = "%s %s reg=0x%02x (log 0x%02x)" % (txn.dir, slv, txn.reg, (txn.reg & 0x7F) >> 1)
    if not txn.payload:
        # The read primitive addresses the request to the slave's *write*
        # byte and reads the echo from the read byte, so the request byte
        # folds with sl & 0xfe whichever one a capture names.
        return "%s req=0x%02x" % (head, read_req_byte(txn.sl & 0xFE, txn.reg))
    try:
        vals = decode_echo(txn.payload)
    except ChkError as exc:
        return "%s echo=FAIL: %s" % (head, exc)
    return "%s echo=OK n=%d vals=%s" % (head, len(vals), _hex(vals))


def cli_decode(path):
    try:
        with open(path) as fh:
            text = fh.read()
    except OSError as exc:
        sys.stderr.write("decode: %s\n" % exc)
        return 1
    try:
        txns = parse_capture(text)
    except ValueError as exc:
        sys.stderr.write("decode: %s\n" % exc)
        return 1
    for txn in txns:
        print(format_transaction(txn))
    return 0


def _parse_op(words):
    """`W 22 2a 20 00 17` -> ("W", 0x22, 0x2A, data); ValueError on bad input."""
    if len(words) < 3:
        raise ValueError("need direction, slave and log-register, got %r" % (words,))
    dir_ = words[0].upper()
    if dir_ not in ("W", "R"):
        raise ValueError("direction must be W or R, got %r" % (words[0],))
    sl, logreg = int(words[1], 16), int(words[2], 16)
    if not 0 <= sl <= 0xFF:
        raise ValueError("slave 0x%02x is not a byte" % sl)
    if not 0 <= logreg <= 0x7F:
        raise ValueError("log register 0x%02x does not fit the 7-bit half" % logreg)
    data = bytes(int(t, 16) for t in words[3:]) if dir_ == "W" else b""
    return dir_, sl, logreg, data


def _encode_line(words):
    """One op -> its capture-format wire line; ValueError on bad input."""
    dir_, sl, logreg, data = _parse_op(words)
    if dir_ == "W":
        toks = ["W", "%02x" % sl, "%02x" % (logreg * 2)]
        toks += ["%02x" % b for b in encode_write(sl, logreg, data)]
        return " ".join(toks)
    return "R %02x %02x   # req byte %s" % (
        sl, (logreg * 2) | 0x80, _hex(encode_read_req(sl, logreg)))


def cli_encode(argv):
    """Logical ops -> capture-format wire lines, the exact inverse of decode.

    Args carry one op; with no args, stdin carries one op per line (blank and
    #/// comment lines skipped).
    """
    ops = [argv] if argv else [
        words for words in (ln.split() for ln in sys.stdin)
        if words and not words[0].startswith(("#", "//"))]
    rc = 0
    for words in ops:
        try:
            print(_encode_line(words))
        except (ValueError, ChkError) as exc:
            sys.stderr.write(
                "encode: %s\nusage: encode [W <sl8> <logreg> <byte>... | R <sl8> <logreg>]...\n" % exc)
            rc = 1
    return rc


def cli_describe(argv):
    """One logical op -> its meaning line."""
    try:
        dir_, sl, logreg, data = _parse_op(argv)
    except ValueError as exc:
        sys.stderr.write("describe: %s\nusage: describe W <sl8> <logreg> <byte>... | R <sl8> <logreg>\n" % exc)
        return 1
    print(describe_op(dir_, sl, logreg, data))
    return 0


# --------------------------------------------------------------------------
# Self-test harness
# --------------------------------------------------------------------------

GROUPS = []


def _group(fn):
    GROUPS.append((fn.__name__, fn))
    return fn


def _selftest():
    failed = 0
    for name, fn in GROUPS:
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 - report, do not traceback
            failed += 1
            print("FAIL %s: %s: %s" % (name, type(exc).__name__, exc))
        else:
            print("PASS %s" % name)
    print("ALL PASS" if not failed else "%d FAILED" % failed)
    return 1 if failed else 0


def _cli(fn, words):
    """Run a printing CLI function; return (exit code, stdout)."""
    buf, err = StringIO(), StringIO()
    with redirect_stdout(buf), redirect_stderr(err):
        rc = fn(words)
    return rc, buf.getvalue()


@_group
def t1_constants():
    T = lambda v: v ^ (v << 1) ^ (v << 2)
    C = [0, 7, 9, 14]
    for x in range(256):
        assert SUBST[x] == T(x & 0xF) ^ ((T(x >> 4) << 4) & 0xFF) ^ C[(x >> 4) >> 2], x
    assert chk_c0(0x22, 0x54, 0x11) == 0xBA
    assert chk_c0(0x74, 0x54, 0x11) == 0xE3  # secondary slave (plan said CC; formula wins)
    assert fold(()) == 0
    assert chk_c1(0x54, 0x22) == 0xB6
    # every triple chk folds {wr,d_i} -- the plan's chained chk_ci misread the window
    assert chk_c1(0x54, 0x33) == 0xC1
    assert read_req_byte(0x22, 0xD4) == 0xA6
    assert len(BK) == 21 and BK[0] == {
        "name": "volume", "cnt": 10, "default": 15, "min": 0, "max": 38}
    assert BK[1]["min"] == 0 and BK[1]["max"] == 1
    assert BK[2]["min"] == -9 and BK[2]["max"] == 9
    assert KIND_NAMES[:7] == ["volume", "mute", "balance", "fader", "bass",
                              "middle", "treble"]
    assert VOL_MAX == 0x26


@_group
def t2_encode():
    assert encode_write(0x22, 0x2A, b"\x11") == bytes([0x11, 0xBA])
    assert encode_write(0x22, 0x2A, b"\x11\x22") == bytes(
        [0x11, 0xBA, 0x54, 0x22, 0xB6])
    # third chk = chk_c1(0x54,0x33)=0xC1 -- the plan's chained window gave 0x56
    assert encode_write(0x22, 0x2A, b"\x11\x22\x33") == bytes(
        [0x11, 0xBA, 0x54, 0x22, 0xB6, 0x54, 0x33, 0xC1])
    for n in (1, 2, 3, 17, 136):
        assert len(encode_write(0x22, 0x2A, bytes(range(n)))) == 3 * n - 1
    assert encode_write(0x74, 0x2A, b"\x11") == bytes([0x11, 0xE3])  # plan said CC
    assert encode_read_req(0x22, 0x2A) == bytes([0xA6])
    assert encode_write(0x22, 0x40, b"\x01") == bytes([0x01, 0x24])  # plan said 00
    # logical register that would overflow the wire byte is an error, not a wrap
    try:
        encode_write(0x22, 0x80, b"\x01")  # wr = 0x100 > 0xff
        assert False
    except ValueError:
        pass
    try:
        encode_write(0x100, 0x2A, b"\x01")
        assert False
    except ValueError:
        pass
    try:
        encode_read_req(0x22, 0x40)
        assert False
    except ValueError:
        pass


@_group
def t3_decode():
    assert decode_write(0x22, 0x54, bytes([0x11, 0xBA, 0x54, 0x22, 0xB6])) == (0x2A, b"\x11\x22")
    assert decode_write(0x22, 0x54, bytes([0x11, 0xBA])) == (0x2A, b"\x11")
    assert decode_write(0x22, 0x54, b"") == (0x2A, b"")
    bad = bytearray([0x11, 0xBA, 0x54, 0x22, 0xB6]); bad[4] ^= 0xFF
    try:
        decode_write(0x22, 0x54, bytes(bad)); assert False
    except ChkError:
        pass
    bad2 = bytearray([0x11, 0xBA, 0x55, 0x22, 0xB6])  # register repeat mismatch
    try:
        decode_write(0x22, 0x54, bytes(bad2)); assert False
    except ChkError:
        pass
    try:
        decode_write(0x22, 0x54, bytes([0x11])); assert False  # n=1: no checksum
    except ChkError:
        pass
    assert decode_echo(bytes([0x05, 0x1B, 0x07, 0x15])) == b"\x05\x07"
    try:
        decode_echo(bytes([0x05, 0x1B, 0x07, 0x16])); assert False
    except ChkError:
        pass
    try:
        decode_echo(bytes([0x05, 0x1B, 0x07])); assert False
    except ChkError:
        pass
    # round-trip over the encode vectors
    for n in (1, 2, 3, 17, 136):
        data = bytes((i * 7 + 3) & 0xFF for i in range(n))
        assert decode_write(0x22, 0x54, encode_write(0x22, 0x2A, data)) == (0x2A, data)


@_group
def t4_parser():
    text = """# comment line
// another
W 22 54 11 ba 54 22 b6        # volume-ish write
0x57 0x22, 0x55, 0xa6          # 0x prefixes + commas, no direction -> error
"""
    try:
        parse_capture(text); assert False
    except ValueError as exc:
        assert "line 4" in str(exc), exc
    txns = parse_capture("W 0x22 0x54 11 ba 54 22 b6\nR 23 d5 05 1b 07 15\n")
    assert txns[0] == Transaction("W", 0x22, 0x54, bytes([0x11, 0xBA, 0x54, 0x22, 0xB6]))
    assert txns[1] == Transaction("R", 0x23, 0xD5, bytes([0x05, 0x1B, 0x07, 0x15]))
    assert parse_capture("# only comments\n\n") == []
    # a leading timestamp/prefix token is skipped
    assert parse_capture("0.001423 W 0x22 0x54 0x11 0xba\n")[0].sl == 0x22
    # an odd hex digit is an error naming the line, not a silent skip
    try:
        parse_capture("W 22 5 11\n"); assert False
    except ValueError as exc:
        assert "line 1" in str(exc), exc
    assert format_transaction(txns[0]) == (
        "W slv=0x22(a:prim,w) reg=0x54 (log 0x2a) dat=11 22 chk=OK")
    assert format_transaction(txns[1]) == (
        "R slv=0x23(a:prim,r) reg=0xd5 (log 0x2a) echo=OK n=2 vals=05 07")
    assert "chk=FAIL" in format_transaction(
        Transaction("W", 0x22, 0x54, bytes([0x11, 0x00, 0x54, 0x22, 0xB6])))
    assert format_transaction(
        Transaction("W", 0x99, 0x54, b"\x11\xba")).startswith("W slv=0x99(?)")
    assert format_transaction(
        Transaction("R", 0x22, 0xD4, b"")).endswith("req=0xa6")


@_group
def t5_describe():
    # Shapes follow sendCustomCommand: 0x01/0x11/0x20/0x21 serialise to 3 bytes
    # [opc, p2, p3]; 0x31 = [opc, 0x10, n, (reg16, val16) x n]; 0x40/0x50 =
    # [opc, 0] or [opc, n, reg16, val16].  Anything else falls through.
    assert describe_op("W", 0x22, 0x2A, bytes([0x20, 0x00, 0x17])) == "volume 23/38"
    assert "clamps" in describe_op("W", 0x22, 0x2A, bytes([0x20, 0x00, 0x27]))
    assert "target 0x20" in describe_op("W", 0x22, 0x2A, bytes([0x20, 0x20, 0x17]))
    assert describe_op("W", 0x22, 0x2A, bytes([0x21, 0x10, 0x01])) == "mute on, target 0x10"
    assert describe_op("W", 0x22, 0x2A, bytes([0x21, 0x10, 0x00])) == "mute off, target 0x10"
    assert "0x10/0x20/0x40/0x80" in describe_op("W", 0x22, 0x2A, bytes([0x21, 0x33, 0x01]))
    d = describe_op("W", 0x22, 0x2A, bytes([0x31, 0x10, 1, 0x00, 0x0B, 0xFF, 0xFD]))
    assert "id=0xb val=-3" in d, d
    assert describe_op("W", 0x22, 0x2A, bytes([0x01, 0x40, 0x01])) == "connect"  # connectForBeep
    assert describe_op("W", 0x22, 0x2A, bytes([0x11, 0x00, 0x00])) == "disconnect"
    assert describe_op("W", 0x22, 0x2A, bytes([0x40, 0x00])) == "volume-memory"
    assert describe_op("W", 0x22, 0x2A,
                       bytes([0x50, 1, 0x00, 0x80, 0xFF, 0xFB])) == "base-property reg=0x0080 val=-5"
    # malformed shapes fall through to bare hex, never a wrong name
    assert describe_op("W", 0x22, 0x2A, bytes([0x20, 0x00])).startswith("write log=0x2a")
    assert describe_op("W", 0x22, 0x2A, bytes([0x01])).startswith("write log=0x2a")
    assert describe_op("W", 0x22, 0x2A,
                       bytes([0x31, 0x10, 1, 0x00, 0x0B, 0xFF])).startswith("write log=0x2a")
    # plain register writes get the convSbpData/convStpData names and ranges
    assert describe_op("W", 0x22, 8, b"\x02") == "sbp reg8 (0xd) = +2: 0..3"
    assert describe_op("W", 0x22, 9, b"\xfa") == "sbp reg9 (0xe) = -6: -6..6, 0xff80 pass-through"
    assert describe_op("W", 0x22, 1, b"\x02") == "stp reg1 (0) = +2: -9..9"
    assert "out of range" in describe_op("W", 0x22, 1, b"\x2a")
    assert describe_op("R", 0x22, 0x2A, b"") == "read request log=0x2a → req byte 0xa6"
    # decode annotates a verified write with its meaning; bare stays bare
    txn = Transaction("W", 0x22, 0x54, encode_write(0x22, 0x2A, bytes([0x20, 0x00, 0x17])))
    assert format_transaction(txn).endswith("chk=OK → volume 23/38")
    assert format_transaction(
        Transaction("W", 0x22, 0x54, encode_write(0x22, 0x2A, b"\x11\x22"))).endswith("chk=OK")
    # CLI surface: encode prints the capture-format line decode consumes back
    assert _parse_op(["W", "22", "2a", "20", "00", "17"]) == (
        "W", 0x22, 0x2A, bytes([0x20, 0x00, 0x17]))
    for bad in (["X", "22", "2a"], ["W", "22"], ["W", "22", "80", "01"]):
        try:
            _parse_op(bad)
            assert False, bad
        except ValueError:
            pass
    rc, out = _cli(cli_encode, ["w", "22", "2a", "20", "00", "17"])
    assert rc == 0 and out.startswith("W 22 54 ")
    assert decode_write(0x22, 0x54, bytes(int(t, 16) for t in out.split()[3:])) == (
        0x2A, bytes([0x20, 0x00, 0x17]))
    rc, out = _cli(cli_encode, ["R", "22", "2a"])
    assert rc == 0 and out == "R 22 d4   # req byte a6\n"
    rc, out = _cli(cli_describe, ["W", "22", "2a", "20", "00", "17"])
    assert rc == 0 and out == "volume 23/38\n"
    rc, _ = _cli(cli_encode, ["W", "22"])
    assert rc == 1
    # no args: ops come from stdin, one per line (# comments and blanks skipped)
    stdin_was = sys.stdin
    sys.stdin = StringIO("W 22 2a 20 00 17\n# comment\n\nR 22 2a\n")
    try:
        rc, out = _cli(cli_encode, [])
    finally:
        sys.stdin = stdin_was
    assert rc == 0 and out == "W 22 54 20 2d 54 00 58 54 17 3d\nR 22 d4   # req byte a6\n"
    # the CLI dispatch must route a bare `encode` to stdin mode too
    stdin_was = sys.stdin
    sys.stdin = StringIO("R 22 2a\n")
    try:
        rc, out = _cli(main, ["x", "encode"])
    finally:
        sys.stdin = stdin_was
    assert rc == 0 and out == "R 22 d4   # req byte a6\n"


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

USAGE = __doc__.splitlines()[0]


def main(argv):
    if len(argv) == 2 and argv[1] == "--selftest":
        return _selftest()
    if len(argv) == 3 and argv[1] == "decode":
        return cli_decode(argv[2])
    if len(argv) >= 2 and argv[1] == "encode":
        return cli_encode(argv[2:])  # no args: ops come from stdin
    if len(argv) >= 3 and argv[1] == "describe":
        return cli_describe(argv[2:])
    sys.stderr.write("usage: %s\n" % USAGE.strip())
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
