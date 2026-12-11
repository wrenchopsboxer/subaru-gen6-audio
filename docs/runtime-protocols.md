# Runtime protocols: head unit ↔ Harman/Kardon amplifier

Everything here is **Established** (byte-level evidence from the shipped QNX
binary `usr/bin/RoutingAdapterAMP`, or the factory wiring/diagnostic
documentation) unless tagged **Inferred** or **Open** (collected in
`open-questions.md`).

## Cast

- `usr/bin/RoutingAdapterAMP` — the head unit's amp adapter ("RAA"). Linked
  against `libAudioManagerRouting.so.1`, `libAudioManagerUtilities.so.1`,
  `libasound.so.2`, `libRoutingAdapterAmpsvcontainer.so`, `libgpioLib.so.1`,
  `libdu_opn.so`, `libdcmmute.so.1`, `libdlt.so.2`.
- The amp DSP is named **YAVP3MW** (runtime commands) and **YAVP3RW**
  (SPI-flash ROM writer) inside the binary; the amp module is the
  Harman/Kardon unit (diagnostic ID "Harman/Kardon Audio Amplifier Version"
  in the dealer database).
- Amp control rides **two overlapping planes** — I²C3 registers and CAN
  `0x301`–`0x316` — both carrying volume/mute/tone with the same `0x26` (38)
  volume ceiling. Which one the shipped configuration drives is selected by a
  transport config byte (Open).

## 1. I²C3 register/command plane (YAVP3MW)

### 1.1 Transport

- The transport open does `open("/dev/i2c3", O_RDWR)` + `devctl` speed set
  `400000` → **400 kHz** bus; the fd is cached.
- The bus-index nibble of the config byte is **inert in this build**: the open
  ignores its arguments, so it is always `/dev/i2c3`.
- Write primitive: builds a 16-byte QNX i2c-mid header
  `{u8 addr7 = (addr>>1)&0x7f, 2, len+1, flag=1, u8 reg, data ≤ 63}` + data,
  then `devctl` mid-write; payloads split into ≤64 B chunks.
- Read primitive: header `{addr7, 2, len ≤ 0x40, flags=1}` → `devctl`
  mid-read.
- A second backend family is **stubs** returning −3/−1 — dead code unless the
  config bit below selects it.

### 1.2 Backend selection and the config byte

- **Address sets** (cfg bit `0x20`):
  - `cfg & 0x20 == 0` → 7-bit slaves `0x11` (primary) + `0x3a` (secondary);
    8-bit bytes `0x22/0x23` + `0x74/0x75`.
  - else → 7-bit `0x12` + `0x32`; 8-bit `0x24/0x25` + `0x64/0x65`.
  - Register indices `0xa`/`0xb` go to the **secondary** pair; all other
    registers to the primary pair.
- **Backend families** (cfg bit `0x40`): `0` → XOR-checksum framing over the
  stub primitives (effectively no-op); `1` → real devctl I/O with the
  256-byte substitution-table checksum of §1.3.
- **Handshake**: probes registers 5/6, then — unless cfg bit `0x80` is set —
  cross-checks against the second-generation address pair; a reg-5 mismatch
  returns **−4** (retry).
- The config byte is derived at init from a config struct:

  ```text
  cfg = cfg[0x19]<<7 | cfg[7] | 0x10 | cfg[0x1a]<<6 | cfg[0x1b]<<5
      → bit7 = keep-first vs cross-check
        bit6 = backend family
        bit5 = address set
        bit4 = always set (constant)
        bits0-3 = bus index (inert — see 1.1)
  ```

  Its origin (service-container config? vehicle variant?) is untraced — Open.

### 1.3 Wire encoding and checksum

- **Logical register × 2 on the wire**; read requests OR in `0x80`, so reads
  are limited to logical registers `0x00..0x3f`.
- Checksum = fold over a 256-byte substitution table `T`:

  ```text
  chk0 = T[d0 ^ T[wr ^ T[sl]]]          first data byte (nested, not chained)
  chki = T[T[wr] ^ d_i]   for i >= 1    fold window = {wr, d_i} only
  read request byte = T[req ^ T[sl]]
  ```

  The table is structural: `T[x] = Tr(x&0xF) ^ ((Tr(x>>4)<<4)&0xFF) ^
  C[(x>>4)>>2]` with `Tr(v) = v^(v<<1)^(v<<2)` (carry-less ×7) and
  `C = [0, 7, 9, 14]`. The previous checksum byte never enters the next fold —
  no chain exists.
- **Write payload layout**: `[d0, chk0]` then `(wr, di, chki)` triples for
  every further byte → payload length `3n−1` for n ≥ 1 data bytes, empty for
  n = 0. Staged writes flush past `0x3fd` bytes (unreachable for known frames
  ≤136 B).
- **Readback echo** is `{value, T[value]}` pairs; a broken twin returns −4.
- `tools/decode_amp_dsp.py` encodes/decodes all of this (self-tested); the
  bus-level byte assembly is **Inferred** until a real capture exists.

### 1.4 Logical commands (`RaadWrp_sendCustomCommand`)

Frames `[opc, target, count, payload…]`, ≤136 B. Whitelisted OPCs:

| OPC | Meaning | Payload |
|---|---|---|
| `0x01` | connect | `[0x01, p2, p3]` (mode bytes) |
| `0x11` | disconnect | `[0x11, p2, p3]` |
| `0x20` | volume | `[0x20, target, vol]`, vol ≤ `0x26` (38) |
| `0x21` | mute | `[0x21, target, on/off]`, targets `0x10/0x20/0x40/0x80` |
| `0x31` | type properties | `[0x31, 0x10, n, (id16, val16)×n]`, n ≤ 16, byte1 hardcoded `0x10` |
| `0x40` | volume memory | `[0x40, 0]` or `[0x40, n, reg16, val16]` |
| `0x50` | base properties | `[0x50, 0]` or `[0x50, n, reg16, val16]` |

Command kinds 1–6 use marker bytes `0x46`/`0x44`/`0x48`/`0xc8` instead of the
plain register path.

### 1.5 Register maps

Sound-type ("stp") map — sound types 0..11 → registers:

- types 0–2 → registers 1/2/3, values clamped −9..+9 (plain single-byte
  writes);
- types 3–11 → `0x81`, `0x82`, `0x101..0x107` — above the `0x7f`
  logical-register ceiling, so they ride inside `0x31`/`0x50` frames; types
  5/6/7/11 are bounded 4/1/3/3.

Sound-bar ("sbp") map — sbp value → register:

| sbp value | Register | Range | Note |
|---|---|---|---|
| `0x80` | 4 | 0..10 | |
| `0xf` | 6 | 0..5 | |
| `0x11` | 7 | 0..3 | wire value = value ^ 3 |
| `0xd` | 8 | 0..3 | |
| `0xe` | 9 | −6..+6 | `0xff80` passes through |
| `0x10`/`0x18` | 10 | −6..+6 | `0xff80` passes through |
| `0x82` | 0xB | 0..2 | |
| `0x81` | 0xC | 0..1 | |

Sbp upper-bound violations error in the firmware (only regs 9/10 clamp).

Init order (`RaadCmd_setBasePropertiesForInit`), p[] = config profile bytes:
`(0x80, 0)` → `(0xd, p[0x26])` → `[0x31, 10, 1, (0xb, p[0x11])]` →
`(0xe, p[0x27])` → `(0x10, p[5])` → `(0x82, p[0x29])`.

### 1.6 Register access helpers

- Version read = a 256-register dump into a `0x104`-byte buffer.
- Mic gain = `readReg(4, 0x41/0x42)`; hw status = `readReg(5, 7)` bit 2 =
  watchdog; virtual-register read = `[0x70, param, adrHi, adrLo]`.
- Init verifies a page-1 read returns `0xc1`; a `dspStatus` gate requires the
  repro flag ≥ 3; an error flag latches on link failure (−7).
- Vehicle-config dependency: iCarInfo/iCarType/speakerAmp/ampKind, RHD bit
  `0x80`, market bit `0x40` (model-number conversion); a mode table of `0x54`
  entries × `0x2c` bytes.
- Request handlers `raadreqc_initBeepSetting` / `raadreqc_initBaseSetting`
  exist on the service-container side.

### 1.7 The 21 backup properties (`BOFFKEEP_RAA_*`)

A contiguous table (stride `0x38`: data ptr, count, inline name, signed
default/min/max) carries the amp's backup properties:

| Name | Count | Default | Min | Max |
|---|---|---|---|---|
| volume | 10 | 15 | 0 | 38 |
| mute | 1 | 0 | 0 | 1 |
| balance | 1 | 0 | −9 | 9 |
| fader | 1 | 0 | −9 | 9 |
| bass | 1 | 0 | −9 | 9 |
| middle | 1 | 0 | −9 | 9 |
| treble | 1 | 0 | −9 | 9 |
| dbe | 1 | 0 | 0 | 4 |
| sr | 1 | 1 | 0 | 1 |
| vb | 1 | 0 | 0 | 3 |
| viclr | 1 | 0 | −9 | 9 |
| vicfr | 1 | 0 | −9 | 9 |
| vse | 1 | 0 | 0 | 3 |
| svc | 1 | 2 | 0 | 3 |
| att | 1 | 2 | 0 | 3 |
| aux | 1 | 0 | −6 | 6 |
| hftxvol | 1 | 0 | −6 | 6 |
| lavm | 1 | 1 | 0 | 1 |
| surround | 1 | 0 | 0 | 1 |
| iccvol | 1 | 0 | 0 | 2 |
| profile | 5 | 19 | 0 | 38 |

The strings are referenced only by the backup walkers, so the kind ↔
soundKind binding is unproven (Open).

## 2. CAN ExtAmp plane (`0x301`–`0x316`)

- Open: `RaaeMid_openCanFile` = `open("/dev/can", 0)` — the **generic** CAN
  device (the same one `acn` and `diag_service` open; no bus number in the
  binary). The factory harness puts the amp on CCU **CAN2** (i101-14 = CAN2H,
  i101-15 = CAN2L — see `wiring.md`); the device↔bus mapping is Inferred.
- RX registration: `RaaeMid_regCanId` = `devctl` with
  `{count=5, 0x301, 0x311, 0x30f, 0x313, 0x315}`.
- TX: `RaaeMid_writeCanFile` = `write()` with 4× retry on EAGAIN/errno 0x3e;
  errno 9 → **−7**, errno 0x2f → **−8**.
- Init (`raaerx_initCan`): open + register + zero eight status slots + send
  init status `{kind 0x8a01, value 4}` via the message link.
- RX analysis (`raaerx_analyzeCanData`): input is a 13-byte driver record;
  CAN ID = `(rec[2] & 7) << 8 | rec[3]`. Slot map:

  | RX CAN ID | slot | status kind |
  |---|---|---|
  | `0x301` | 0 | `0x8a02` |
  | `0x311` | 1 | `0x8a03` |
  | `0x30f` | 2 | `0x8a04` |
  | `0x313` | 3 | `0x8a05` |
  | `0x315` | 4 | `0x8a06` |

  On change the record is copied into a per-slot buffer and a notification
  `{kind, tick, len=0xd, data[8]}` goes out via `RAAU_LM_send_message`.
- TX senders: `sendCanId303/304/305/306/307/308/310/312/314/316` plus
  connect-oriented `sendCanId307`, `sendCanId306ForConn`,
  `sendCanId303ForConn`.
- Payload setters:
  - `setCanId303Data`: kind 1 = volume clamped `0..0x26`; kinds 2..6 = ±9 tone
    fields (`value+9`, ≤ `0x12`); kinds 0/7 = bool flags.
  - `setCanId306Data` ("ForConn"): two channels — mute (0/1, gated by an
    enable byte) + per-channel volume ≤ `0x26`.
- Status helpers: `chgConnectSts`, `chkExtAmpSpeakerSts`,
  `chkExtAmpPowerIcSts`, `setPowerIcFaultInfo`, `getExtAmpVersion`,
  `setAmpInit`.
- The amp IDs are **absent from the vehicle CAN map** (the 43-ECU table has no
  amp entry): `0x301`–`0x316` are a separate addressing plane.
- Per-ID semantics for `0x304/0x305/0x307/0x308/0x310/0x312/0x314/0x316` are
  not recovered (Open).
- `RAAU_LM_send_message`: per-FDkind cached socket, `sendto`, 3 retries with
  50 ms sleeps — the message-link transport toward the AudioManager /
  service-container side (`am::IAmRoutingClient` symbols present).

## 3. ALSA PCM plane (wave / beep channel)

- The PCM object opens `snd_pcm_open(&handle, NULL, 0, 1)` — ALSA
  **"default"** device, playback, **non-blocking**; the plugin-channel literal
  is `"Wave playback channel"`.
- The only caller chain is the speaker-check request → `playWave` →
  `Initialize` → PCM-channel init: this path is the **speaker-check / beep
  wave channel, not the music stream**.
- Setup details: `snd_pcm_set_filter(handle, 0, [7])`; buffer params (`0xc00`
  etc.); format tags 6→`0xe`, 7→`0xf`, `0x18`→`0xd`; RIFF/RIFX header check.
- Playback loop: `select` on the PCM fd with a **300 µs** timeout → write /
  event-check; continuation check = `snd_pcm_plugin_flush`.
- The continuous music path is **not in this binary**: the linked
  `libAudioManagerRouting.so.1` + `am::IAmRoutingClient` symbols place
  AudioManager routing (`/org/adit/audiomanager/routing/ivs`) as the upstream
  client of the ALSA stack. A separate `AudioManager` process is observed on
  the in-car network.

### Sound-path facts (no encoder exists)

- The libasound clients in the whole rootfs are exactly five:
  `RoutingAdapterAMP`, `beep`, `mix_ctl`, `wave`, `waverec`.
- `libAudioManagerRouting.so.1` needs libxml2 + libz and **not** libasound —
  a config-driven routing engine whose only in-rootfs consumer is
  RoutingAdapterAMP. `SubAudioManager` also lacks libasound (a
  service-container member; role unproven — Open).
- The rootfs inventory (528 files: basefs 474 + boot root 43 + a second
  rootfs 11) contains **zero firmware blobs** (no `.bin`/`.hex`) and no
  io-audio or audio-config entries — no HU-side codec firmware is evidenced.
- Zero encoder vocabulary anywhere (0 hits for encode/aac/mp3). All audio
  assets are uncompressed 16-bit PCM: `etc/audio/Silent.WAV` + 7 beeps (mono
  48 kHz), diag speaker-check tones `spc_L/R` (stereo 48 kHz) and `spc_bcL/R`
  (stereo 44.1 kHz).
- Conclusion: "encoding" in this system = **decoding sources to PCM + routing
  them**; the HU-side DAC feeds the amp's analog inputs (`wiring.md`).

## 4. GPIO

- DSP power: GPIO register `0x40000510` (`RaadCmd_dspPowerCntrol`; failure
  log "RaadCmd_dspPowerCntrol NG").
- PROG_DONE: GPIO register `0x40000658`, polled 21×50 ms
  (`RaadCmd_waitProgDone`) — the flash-writer completion handshake.

## 5. Return codes

| Code | Meaning |
|---|---|
| −21 (`0xffffffeb`) | busy / retry |
| −7 (`0xfffffff9`) | link / AVP failure → error flag latches; also CAN write errno 9 |
| −4 | backend cross-check mismatch / retry |
| −3 / −1 | stub primitive returns |
| −8 | CAN write errno `0x2f` |
