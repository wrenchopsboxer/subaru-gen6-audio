# Subaru Outback MY2023 — factory under-seat audio amplifier connectors and CAN communication pair

## Scope and answer

For the amplifier-equipped system in the 2023 Outback factory service manual, the amplifier connections are **A / R81 (30 cavities)** and **B / R82 (24 cavities)**. The factory electrical specification documents **CAN communication (+) on R82-8** and **CAN communication (−) on R82-7** as the amplifier's communication pair; no other communication cavity is assigned in that pin table [5][6].

This identifies the factory configuration, not the label/part number of the physical amplifier in a given car. Housing-maker and orderable mating-plug part numbers have not been verified. Subaru references R81 and R82 are circuit/connector identifiers, not purchase part numbers [5][6].

## Connector face and orientation

Use the attached **ET-11212** amplifier terminal/socket view, extracted from the same electrical-specification page. In that amplifier drawing, R82 has top row **12 to 1 from left to right**, and bottom row **24 to 13 from left to right**; R81 similarly has 15 to 1 on the top and 30 to 16 on the bottom, with the physical spacing/keying shown in the figure. The harness connector insets in WI-94855 are mirrored relative to this amplifier view. Do not mix the views; identify cavity numbers and housing keying rather than guessing by left/right position [5][6].

## R82 / B — 24-cavity signal/control connector

All assignments below come from the factory terminal table. Factory terminology “main voice” and “interrupt voice” is preserved; these are distinct from the communication pair [5].

- **1:** Mute [5].
- **2:** LH main voice input (−) [5].
- **3:** LH main voice input (+) [5].
- **4:** RH main voice input (−) [5].
- **5:** RH main voice input (+) [5].
- **6:** Shield ground [5].
- **7:** CAN communication (−); wiring-diagram amp label **TX−** [5][6].
- **8:** CAN communication (+); wiring-diagram amp label **TX+** [5][6].
- **9, 10, 11:** No function assigned in the factory table (—) [5].
- **12:** ACC power supply; factory standard **11–15 V with ACC ON** [5].
- **13:** No function assigned (—) [5].
- **14:** Interrupt voice input (−) [5].
- **15:** Interrupt voice input (+) [5].
- **16, 17:** No function assigned (—) [5].
- **18:** Shield ground 2 [5].
- **19–24:** No function assigned (—) [5].

### Exact communication wiring

The B2244 amplifier-communication diagnostic explicitly checks continuity between **CCU i101-14 and amplifier R82-8**, and between **CCU i101-15 and amplifier R82-7**. The wiring diagram names the CCU ends CAN2H/CAN2L; the amplifier-side TX+/TX− silkscreen labels name this same CAN pair, not a separate interface [2][6].

```text
CCU i101-14  CAN2H  ─── amplifier R82-8  CAN+ / TX+
CCU i101-15  CAN2L  ─── amplifier R82-7  CAN− / TX−
```

This is the separate CCU–amplifier communication connection. Do not substitute the CCU's other CAN connector pins or assume the OBD diagnostic pair is the same physical bus [5][6].

## R81 / A — 30-cavity power and speaker connector

### Power

- **1:** Backup power supply, **+B**, battery voltage [5][6].
- **16:** Backup power supply 2, **+B2**, battery voltage [5][6].
- **3:** Ground [5][7].
- **18:** Ground 2 [5][7].

B2244 independently instructs checking both R81-1 and R81-16 against chassis ground. This is not a bench-startup recipe: correct wake/control behaviour and actual hardware identity remain outside this wiring lookup [2].

### Speaker outputs — pair order is (+ / −)

- **8 / 23:** Woofer [5][7].
- **9 / 24:** RH side tweeter [5][8].
- **10 / 25:** Instrument-panel center speaker [5][7].
- **11 / 26:** LH front door speaker [5][8].
- **12 / 27:** RH front door speaker [5][8].
- **13 / 28:** LH side tweeter [5][8].
- **14 / 29:** LH rear door speaker [5][7].
- **15 / 30:** RH rear door speaker [5][7].

**2, 4–7, 17, 19–22:** No function assigned in the factory pin table (—). The speaker (−) assignments are not the documented power-ground terminals; do not use speaker-return pins as chassis/power ground [5][7][8].

## Communication-pair conclusion and limits

**Verified external-harness conclusion:** The communication pair that reaches the external amplifier is explicitly CAN +/− on R82-8/7, and the B2244 diagnostic names its CCU ends CAN2H/CAN2L. Use a CAN measurement interface for that pair [2][5][6].

**Not established:** The manual is not an amplifier PCB schematic. It does not rule out internal buses inside the CCU or amplifier, internal test pads, or undocumented uses of cavities marked —. Such internal access requires the actual amplifier part label, PCB identification, and electrical tracing; a blank factory-table entry is not proof of a physically unconnected pin [5].

**Firmware interpretation:** The head-unit binary carries a CAN amplifier-control plane (IDs 0x301–0x316 over the generic CAN device); the harness gives that plane a physical home on CCU CAN2, so the software side and the wiring agree on CAN [4][5][6].

## Mating/breakout harness options — manufacturer claims, not tested fit

AutoHarnessHouse lists **AHH-7881** as its 30-pin Harman Kardon/JBL amplifier jumper, and **AHH-7583** as the companion 24-pin adapter with an ignition-switched breakout. Both current manufacturer pages list 2015–2026 Outback with Harman Kardon within the applicable 30+24-pin connector family. These are assembled harness product IDs, not bare-housing manufacturer part numbers [9][10].

For an EU-market car, confirm housing keying against ET-11212 and the actual amplifier. If ordering for a CAN tap, obtain explicit confirmation that the 24-pin harness passes **R82-7 and R82-8** through and can expose them; the advertised breakout is for the ignition-switched wire, not a preconfigured CAN breakout. Exact EU-unit fit and CAN-wire population were not physically verified [5][10].

## Supplied artifacts

- `amplifier-terminal-view.webp`: OEM ET-11212, including the amplifier housing and terminal/socket numbering.
- `factory-amplifier-wiring-3a-3c.pdf`: original vector wiring diagrams WI-94855 through WI-94857, three pages, without telematics variant.

No vehicle communication, injection, probing or physical disconnection was performed. The result is a factory-document lookup cross-checked against the corresponding wiring diagrams and diagnostic procedure.

```text
## Sources

[2] Factory service manual, B2244 "Amplifier Communication" diagnostic — pin checks
[4] docs/runtime-protocols.md — head-unit static-analysis finding (CAN amp control plane); not proof of external wiring
[5] Factory service manual, electrical specification — full R81/R82 amplifier pin table
[6] Factory wiring diagram WI-94855 — amplifier power and CCU communication, connector faces
[7] Factory wiring diagram WI-94856 — rear/center/subwoofer outputs
[8] Factory wiring diagram WI-94857 — front/tweeter outputs
[9] https://www.autoharnesshouse.com/store/AHH-7881 — Manufacturer AHH-7881 30-pin jumper fitment
[10] https://www.autoharnesshouse.com/store/AHH-7583 — Manufacturer AHH-7583 companion 24-pin ignition breakout
```
