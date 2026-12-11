# Subaru Gen6 Audio

What the audio system of the Subaru Gen6 head unit (FM1W family — FM1WHM /
FM1WMM / FM1WBM, media set FM1WxM073-980) and its **Harman/Kardon external
amplifier** actually is: recovered from the shipped QNX userspace, the factory
service documentation (ET-11212 wiring, B2244 diagnostic), and the dealer
update media. Reference vehicle: 2023 Subaru Outback (BT), EU market, HK
audio.

## The signal path

1. Source services (BT audio, DAB, DTV, deck, CarPlay, Android Auto) decode
   their formats to PCM inside service-container libraries.
2. An **AudioManager routing engine** (`libAudioManagerRouting.so.1`, service
   `/org/adit/audiomanager/routing/ivs`, a separate `AudioManager` process on
   the in-car network) selects and mixes; it is XML+zlib config-driven and
   does **not** link ALSA itself.
3. PCM reaches ALSA; the head unit's DAC converts to **analog line level**.
4. Two analog pairs run to the amplifier: L/R program (R82-2..5) and an
   interrupt/announcement pair (R82-14/15).
5. The amp's DSP (YAVP3MW, inside the amp module) processes and amplifies to
   **eight speaker outputs** (woofer, 2 tweeters, IP-centre, 4 doors).

There is **no codec-style encoder** in the evidence: every audio asset is
uncompressed 16-bit PCM, the only conversion machinery is ALSA's plugin layer
(sample-rate/format adaptation), and the rootfs holds zero firmware blobs.
"Encoding" in this system = decoding sources to PCM + routing them.

## Control planes

Amp control is not on the audio path. Five planes, all recovered:

| Plane | Transport | Carries |
|---|---|---|
| DSP control | `/dev/i2c3` @ 400 kHz | connect/disconnect, volume, mute, tone/EQ registers, version, mic gain, hw status |
| ExtAmp CAN | `/dev/can`, IDs `0x301`–`0x316`; physically CCU **CAN2** (i101-14/15) | amp status RX + volume/mute/tone/connect TX |
| Audio payload | ALSA `default` PCM, non-blocking | speaker-check / beep wave channel only — **not** music |
| DSP power/boot | GPIO | power `0x40000510`, PROG_DONE `0x40000658` |
| DSP firmware | SPI-flash ROM writer (YAVP3RW) | chip erase, register-init tables, REPRO chunk stream (`0x8601`/`0x8701`, CRC32-verified ≤256 B chunks) |

The two control planes overlap in function (both carry volume/mute/tone with
the same `0x26` volume ceiling): CAN is the vehicle-integration face, I²C the
direct DSP-register face. The factory harness documents a CAN pair and **no**
I²C/SPI wires to the amp — which plane the shipped configuration drives, and
where `/dev/i2c3` physically ends, are open questions.

## Contents

| Path | What it holds |
|---|---|
| `docs/runtime-protocols.md` | I²C3/YAVP3MW wire protocol (framing, checksum, commands, register maps, the 21 backup properties), CAN ExtAmp plane, ALSA wave channel, sound-path facts, GPIO, return codes |
| `docs/firmware-repro.md` | YAVP3RW flash writer, the REPRO chunk protocol, where the image comes from, dealer-tool flashability |
| `docs/wiring.md` | ET-11212 harness evidence: R81/R82 pinouts, CAN2 mapping, analog pairs, mute/ACC, speaker list, bench breakout note |
| `wiring/` | Source-cited factory lookup: per-pin R81/R82 tables with manual citations, ET-11212 terminal view, WI-94855–57 wiring diagrams |
| `docs/open-questions.md` | What the evidence does not settle |
| `tools/decode_amp_dsp.py` | Stdlib-only encoder/decoder/describer for the I²C3 protocol; `--selftest` runs the assert groups |

## Confidence vocabulary

- **Established** — byte-level evidence from the shipped binary or the
  factory wiring/diagnostic documentation.
- **Inferred** — strong evidence with one named confirmation step.
- **Open** — the evidence does not settle it; collected in
  `docs/open-questions.md`.
