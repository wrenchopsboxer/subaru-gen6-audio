# Factory harness wiring (ET-11212)

Source: Subaru service-manual material — the ET-11212 amplifier-socket
illustrations, the B2244 "Amplifier Communication" diagnostic, and an
AutoHarnessHouse catalogue — supplied 2026-12-11. The manual's edition/market
is not stated; treated as factory truth (TRUSTED-SOURCE), not re-derived
here. R81/R82/i101 are Subaru connector identifiers, not orderable housing
part numbers. The source-cited per-pin lookup and the factory artifacts
(ET-11212 terminal view, WI-94855–57 wiring diagrams) live in `../wiring/`.

## Connectors

The factory amplifier has two connectors:

- **A / R81 — 30-pin**: power, grounds, speaker outputs.
- **B / R82 — 24-pin**: audio inputs, CAN, mute, ACC.

### R82 — control and audio-input pinout

| Pin | Function |
|---|---|
| 1 | Mute |
| 2 / 3 | Left audio input − / + |
| 4 / 5 | Right audio input − / + |
| 6 | Shield ground |
| 7 | CAN− / CAN-L — labelled **TX−** at the amplifier |
| 8 | CAN+ / CAN-H — labelled **TX+** at the amplifier |
| 12 | ACC power supply — 11–15 V with ACC ON |
| 14 / 15 | Interrupt/announcement audio input − / + |
| 18 | Shield ground 2 |

Pins 9–11, 13, 16–17, 19–24: **no function assigned** in the factory table.

### R81 — power and speaker pinout

Power: +B pin 1, +B2 pin 16, GND pins 3 and 18.

Speaker pairs (positive / negative):

| Speaker | + / − |
|---|---|
| Woofer | 8 / 23 |
| Right tweeter | 9 / 24 |
| Instrument-panel centre | 10 / 25 |
| Left front door | 11 / 26 |
| Right front door | 12 / 27 |
| Left tweeter | 13 / 28 |
| Left rear door | 14 / 29 |
| Right rear door | 15 / 30 |

Pins 2, 4–7, 17, 19–22: no function assigned. Speaker-negative terminals are
**not** power grounds.

### CCU-side mapping

`CCU i101-14 = CAN2H → amp R82-8`, `CCU i101-15 = CAN2L → amp R82-7`. This is
independently confirmed by the B2244 "Amplifier Communication" diagnostic,
not merely by the TX± silkscreen labels.

**No SDA or SCL pin is documented on either connector.** R82-7/8 are a CAN
pair, so they are not an I²C tap point.

## What this establishes about the software planes

1. **The CAN ExtAmp plane has a physical home**: `0x301`–`0x316` ride a CAN
   pair that really reaches the amp — CCU CAN2. The binary opens the generic
   `/dev/can` (no bus number), so the device↔CAN2 mapping stays Inferred;
   confirm via the QNX CAN driver config or a car-day probe (TX `0x303`,
   watch CAN2).
2. **The audio link is analog**: R82-2..5 (L/R line inputs) and R82-14/15
   (interrupt/announcement pair) are analog ± pairs — the DAC sits in the HU
   and the amp receives line level. Consistent with the software side (zero
   i2s/tdm/codec evidence; ALSA PCM + the wave/beep channel are the only
   audio machinery). The interrupt/announcement pair is the candidate home of
   the wave/beep channel — Inferred, function match only.
3. **The I²C3 endpoint is the sharper open question**: the binary opens
   `/dev/i2c3` unconditionally, yet no I²C wire is documented to the amp.
   Open readings: (a) the shipped config selects the CAN backend and the I²C
   path is dormant or variant-specific; (b) an unassigned R82 cavity carries
   SDA/SCL on this trim; (c) `/dev/i2c3` terminates on a CCU-internal device,
   not the amp. The same tension applies to the YAVP3RW writer path — no SPI
   wires are documented either.
4. **Mute hardwire ↔ `libdcmmute.so.1`**: R82-1 is a dedicated Mute pin and
   RoutingAdapterAMP links `libdcmmute.so.1` — correlation Inferred (naming +
   function); confirm by inspecting libdcmmute or finding the mute call in
   the RAA code.
5. **Power sequencing parallels**: R82-12 ACC (11–15 V) is the amp's hard
   power sense; the GPIO `0x40000510` DSP-power control is the software side.
   Whether the GPIO gates the amp rail, an internal DSP rail, or another
   device is unresolved.
6. **TX± label oddity**: the amp-side silkscreen says TX−/TX+ while the CCU
   side and B2244 say CAN2H/CAN2L. Recorded as-is; whether the amp module's
   own schematic calls those pins UART TX/RX (re-purposed as CAN by Subaru)
   is unproven — needs the amp PCB/part identification.

## Bench / breakout note

AutoHarnessHouse lists **AHH-7881** (30-pin amplifier jumper) and **AHH-7583**
(companion 24-pin adapter); their manufacturer fitment lists include 2023
Outback with Harman Kardon. For a CAN breakout it is **unverified** whether
the 24-pin adapter passes through / exposes pins 7/8 — its advertised breakout
is the ignition-switched (ACC) wire. Exact EU-unit fit and bare connector
housing part numbers remain unverified.
