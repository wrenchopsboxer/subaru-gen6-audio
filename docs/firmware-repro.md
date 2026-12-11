# Firmware path: YAVP3RW and the REPRO chunk stream

The amp DSP's program image is **not** a file anywhere on the head unit and
**not** embedded in `RoutingAdapterAMP`: it arrives as small CRC32-verified
chunks streamed from a peer process over the message link, and is burned into
the amp's SPI flash by the **YAVP3RW** ROM-writer protocol. Everything here
is Established from the binary unless tagged otherwise.

## 1. The writer protocol (YAVP3RW)

- Init (`RaadWrp_initRomWriter` → ROM-writer init) builds a config struct:
  `Clki = 0x6000` (24576), `PllFreq = 0x2710` (10000), plus `SpiMaxSck` /
  `SpiRxDly` timing bytes; log
  `"[RAA -> DSP]YAVP3RW_Init Clki:%d, PllFreq:%d SpiMaxSck:%d SpiRxDly:%d"`.
  Validation ranges: Clki 10000–25000, PllFreq clamped `0x10..0x4000`,
  several cfg bytes bounded 0/1; retries on −4. The same cfg-byte derivation
  as the runtime plane applies (bit7 keep-first, bit6 backend family, bit5
  address set, bits0–3 bus index — inert).
- The writer body uses a long register-init table, MMIO accesses
  (`0x431008`/`0`, `0x432008`/`0x62`, `0x432028`/`0x62`) and mode tables
  (0x3000 / 0x6000).
- **Chip erase** (`RaapWrp_exeChipErase`): command bytes `[0xC7, 5, 6, 4, 1, 0]`
  with WriteEnable/WriteDisable/StatusMask/ReadyStatus handling; status polled
  ≤300×10 ms; log `"[RAA -> DSP]YAVP3RW_ChipErase ret:%d cnt:%d …"`.
- **Page program** (`RaadWrp_exePageProgram`, log names
  `YAVP3RW_PageProgram`): stores (data, size) in a write descriptor
  (+0x00 offset, +0x08 pData, +0x10 size, +0x14..0x1a command bytes
  `[3, 2, 5, 6, 4, 1, 0]`) and drives a flash state machine: retries ≤4 on −4,
  status polls ≤100 while {1, −4}, a step sequence 0x30→0x33.
- Each page moves ≤ `0x1000` B as a 15-byte little-endian addr/len header
  (its trailing 7 bytes are the descriptor command bytes) plus, on the last
  partial page, 4-byte padding from a padding table.
- Success advances the descriptor offset by the chunk size, accumulates the
  total byte count, and ACKs (see §3).

## 2. Repro start

`RaadReqc_reqReproStart` = DSP power on (GPIO `0x40000510`) + set the repro
flag + initRomWriter/chip-erase/reset the descriptor + message-link opcode
`0x8111`. Failure log: "RaadCmd_exeReproStart NG".

## 3. The REPRO chunk protocol

- The dispatcher (`RaadDist_handler`) routes message-link opcode **`0x8601`**
  to `RaadReqc_reqReproWrite`.
- Record layout (field offsets): `+0x10` dataNo (u16, sequential — must equal
  expected+1 with a `0xffff`→0 wrap), `+0x12` len (u16), `+0x14` data
  (**≤ `0x100` B, 4-aligned**), `+0x114` u32 CRC32.
- `RaadCmd_checkReproData` (log names `raadcmd_checkReproDatasize` /
  `raadcmd_checkCrc32`) re-computes the CRC32 (poly `0xEDB88320`, init
  `0xFFFFFFFF`) and bounds the size; `RaadCmd_exeReproWrite` then calls the
  page programmer.
- Per-chunk ACK: opcode **`0x8701`** + dataNo + status — **0** OK, **1**
  write-or-dataNo error, **2** CRC error.
- After programming, PROG_DONE (GPIO `0x40000658`) is polled 21×50 ms
  (`RaadCmd_waitProgDone`).

## 4. Where the image comes from

- The chunks are streamed by a **peer process outside RoutingAdapterAMP**; the
  producer is unidentified (Open). Candidates from the in-car logs: the
  `mvup_*`/`rpanz_*` update stack, or a `REPRO@qnx/SystemInformation` client.
- The amp is **not reachable from the dealer reflashing tools**: SSM4's
  FlashWrite2/CUW writer classes stop at the 20 J2534-reachable ECU units
  (ECM/TCM/HCU/BIU/EyeSight/…); no AUDIO/AMP row exists in any regional pack
  database, and neither engine carries a CCU/AVN/NAVI/AUDIO/HEAD symbol — the
  head unit itself is outside that tool family's matrix.
- The head unit's own update lane: a USB stick carries `ALLUPD-NAVI.pkg`
  beside `REPRO_MNG.csv`; the in-car updater
  (`rpanz_fileope_check_media_directory`) reads the manifest and
  version-checks (`chk_version` before/after the MSOC part number).
  `REPRO_MNG.csv` columns are `ASSY part no, MSOC, VCPU, CID, AUDIO, RADIO,
  DTV, SXM, MAP, GRC` — the **AUDIO column is NA in all 94 rows** (only MSOC
  is version-managed), so this package family does not version-manage amp
  software as a module. A companion `ssm_repro.csv` lists CCU/SBR `EcuData`
  entries (`A1–A12.PKG`) whose files are absent from the media.
- The package is a DENSO **NAVI v4 container** (unencrypted): groups
  `NAVIQRFS` (QNX rfs → basefs, which contains RoutingAdapterAMP — the binary
  carries 7× `YAVP3MW` + 6× `YAVP3RW` protocol strings), `NAVILRFS` (Linux
  rfs), `NAVIHVOS` (kernel + VM configs), `NAVIVR` (VR image). The amp
  software thus rides **inside the container**; a standalone, separately
  branded amp blob has not been found in it.

## 5. What this means for reflashing the amp

The mechanism exists and is fully recovered: power → repro flag → chip erase
→ CRC32'd ≤256 B chunks over the message link → page program → PROG_DONE →
ACK. What is missing is only the **sender**: until the peer process that
produces the `0x8601` chunks is identified (an update-lane process is the
leading candidate), the amp's firmware provenance ends at the HU's door.
