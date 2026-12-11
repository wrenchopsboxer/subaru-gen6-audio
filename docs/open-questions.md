# Open questions

What the recovered evidence does **not** settle. Grouped by domain; each item
names the confirmation step that would close it.

## Protocol / configuration

1. **Which config bits the shipped car uses** — address set `0x11/0x3a` vs
   `0x12/0x32`, backend family, keep-first vs cross-check. The iDspMode
   value's origin (service-container config? vehicle variant?) is untraced.
   The harness evidence tilts toward the CAN plane for shipped control (no
   I²C wire documented on the amp connector), but the config trace is still
   missing. *Close by: finding the iDspMode source in the service-container
   config or the vehicle-variant data.*
2. **Bus-index nibble inert** — the transport open ignores its arguments in
   this build; a multi-bus retarget would need a different build or the
   `slm-config-i2c.xml` wiring (contents not yet extracted; they ship in the
   boot rootfs and likely hold the authoritative bus/slave configuration).
3. **Family-A backend is stubs** — dead code unless cfg bit `0x40 = 0`; which
   family the shipped config selects is unknown.
4. **Per-ID CAN semantics** for `0x304/0x305/0x307/0x308/0x310/0x312/0x314/0x316`
   are not recovered (only the 303/306 setters and send-wrapper names are).
5. **One RAA command handler is unidentified** (an RAA command handler by
   context only).
6. **No bus capture exists** — the decoder's capture grammar is synthetic;
   the byte assembly is Inferred, and the `--selftest` proves encode/decode
   identity, not car ground truth. *Close by: a logic-analyser sample of
   `/dev/i2c3`.*
7. **BOFFKEEP kind ↔ soundKind binding unproven** — the 21 backup-property
   strings are referenced only by the backup walkers.

## Wiring / hardware

8. **Physical endpoint of I²C3 / the YAVP3RW writer** — no SDA/SCL (nor SPI)
   pin is documented on either amp connector, yet the binary opens
   `/dev/i2c3` unconditionally and the writer drives MMIO. *Close by: amp
   PCB/part identification, a QNX hardware trace, or extracting the boot-
   rootfs I²C config.*
9. **`/dev/can` ↔ CAN2 mapping** — which controller the generic CAN device is.
   *Close by: the QNX CAN driver config (devn confs) or a car-day probe
   (TX `0x303`, watch CAN2).*
10. **Mute pin ↔ `libdcmmute.so.1`** — correlation only. *Close by:
    inspecting libdcmmute or finding the mute devctl/GPIO call in RAA.*
11. **TX± vs CAN2H/CAN2L label conflict** — the amp-side silkscreen may be
    UART-named; unproven without the amp PCB.
12. **Wave/beep channel ↔ interrupt/announcement pair** — Inferred from
    function match only.
13. **GPIO `0x40000510` target** — whether it gates the amp rail, an internal
    DSP rail, or another device.
14. **Bench breakout** — whether AHH-7583 passes through/exposes R82 pins
    7/8 is unverified (its advertised breakout is the ACC wire).

## Update lane / firmware provenance

15. **The REPRO peer is unidentified** — the process that produces the
    `0x8601` chunks. Leading candidates: the `mvup_*`/`rpanz_*` update stack
    or a `REPRO@qnx/SystemInformation` client.
16. **`REPRO_MNG.csv` semantics when present** — its absence is harmless
    (verified in-car), but what presence does is unknown; its AUDIO column is
    NA in all 94 rows.
17. **Standalone amp blob?** — the package's `yavp` grep hits all resolve to
    the basefs copies; whether a separately branded amp image lives elsewhere
    in the container (or in the VR image) is unexamined.

## Routing internals

18. **`SubAudioManager`'s role** — a service-container member without
    libasound; unproven.
19. **`libAudioManagerRouting.so.1` internals** — the routing/mixing mechanism
    and the PCM endpoint have not been analysed; the routing engine is
    XML+zlib config-driven, but its configuration files are not in hand.
