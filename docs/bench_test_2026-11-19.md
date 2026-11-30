# Bench test 2026-11-19: WLED strip and Light Blade data signal

Controller: Gledopto **GL-C-618WL "Elite 4D-EXMU"** (ESP32 + Ethernet, 4 outputs), WLED 0.15.4, `192.168.0.136`.
Configs used: `wled_backup/2026-11-08_strip_default` and `wled_backup/2026-11-08_light_blade_single`.

> **Update 2026-11-24:** the root cause turned out to be the controller. Its data outputs only reach about 2.1 V when high, but this model has an onboard level shifter and should give more than 4 V. See "Follow-up 2026-11-24" near the end of this file. The findings below are still accurate measurements, but "3.3 V logic" was really a faulty 5 V output.

## Summary

The controller's data outputs are effectively **3.3 V logic with no working 5 V level shift**.
WS281x chips need a data "high" of about 0.7 × VDD, so whether anything works depends on the supply voltage:

| Supply | 210-LED strip | Light Blade |
|---|---|---|
| 5.34–5.35 V | Dark. Lights briefly when the AC is cut. | Dark. Lights briefly when the AC is cut. |
| 4.85 V | Lit, but random colors even on a static solid red (garbled data). | not tested |
| ~4.6 V | Works: clean solid red, preset 1 runs normally. | Only partly works. See below. |

The brief flash when the AC is cut is the giveaway: as the supply sags, 0.7 × VDD drops below 3.3 V and the chips can read the data for a moment.

## LED strip

- WLED was on and sending data the whole time; the strip was dark only because of the data threshold.
- At about 4.6 V the strip works. Preferred default: **preset 1 "FreqpixelsRED"** (effect 141 Freqpixels, sound-reactive, palette 4 "* Color Gradient", colors red/black/black, brightness 128). It is also the boot preset.
- With no sound, this effect looks dim or dark. That is normal.

## Light Blade (4 boards, all filaments soldered)

All four boards behave the same, so this is not a damaged part.

At about 4.6 V on the supply:
- **U1** (D1–D3) and **D4** (U2_R) animate at the full frame rate.
- Everything from U2's G/B onward (D5, D6, U3–U10, the filaments) only takes an occasional valid frame. The animation jumps at random times.

Why: each WS2811 is fed through a 100 Ω filter resistor (R11 for U1, R12 for U2, …), so at 4.6 V in the chips only see about 4.3 V. That is low enough for U1 to read the 3.3 V data, but U1's relayed data to U2 is not reliable. At 5.35 V, U1 can't read the 3.3 V data at all, so there is no comfortable supply voltage with this controller.

Relevant parts on the U1 → U2 hop (from `light_blade/light_blade.kicad_pcb`):

| Path | Parts |
|---|---|
| Data | U1 pin 5 (DOUT, `/DATA1`) → R2 33 Ω → U2 pin 6 (DIN) |
| U2 supply | +5V → R12 100 Ω → U2 pin 8 (VDD), C2 100 nF to GND |
| U1 input | `IN` data → R1 33 Ω → U1 pin 6 (DIN) |

Other observations:
- **WLED LED type 24 (400 kHz) made it worse:** U1 flickers and the rest latch solid white. The chips run in 800 kHz mode with SET floating. The config was reverted to type 22 (WS281x, 800 kHz).
- **A bad data or GND contact** at the XH connector or the screw terminals caused confusing behaviour. The blade needed replugging several times. With a floating data line, the chips latch random data, often solid white.
- **A multimeter can't confirm data on `IN` with a static scene:** WLED sends a short frame only about twice a second, so the DC average is about 0 V.
- **A probe slip that shorted 5 V onto `IN` data** made the controller reboot. GPIO 16 still worked afterwards.

### Four blades chained (IN → OUT)

- The prebuilt XH blade-to-blade cables were the "reversed" type: pin 1 ↔ pin 3, which swaps +5V and GND. They were re-pinned to straight-through before power-up.
- WLED output 1 was set to 40 pixels, and the show ran with `tools/blade_show.py --blades 4`.
- Result at 4.6 V, measured on every blade's `IN`: blade 1's 12 small LEDs (U1–U4) animate. Its filaments (U5–U10) stay dark, and blades 2–4 stay fully dark. The chain breaks at U4 → U5 on blade 1: U4 pin 5 → R5 33 Ω → U5 pin 6, with U5 VDD through R15 and C5.
- Not yet isolated: blade 1 alone with the same cables, and the voltage and continuity checks on U5, R5 and R15. Paused until the level shifter arrives.

## Recommended fix

Give the blade a real 5 V data signal instead of tuning the supply:

1. **74AHCT125 level shifter** (preferred). Power it from 5 V. GPIO 16 goes to 1A, 1Y goes to the blade's `IN` data, and 1OE goes to GND. Then run the supply at about 5.0–5.2 V. The strip works on the same shifter at full voltage.
2. **Sacrificial pixel** (parts on hand). Put one pixel cut from the strip between the controller and the blade, powered through a silicon diode (1N4001/1N5408) so it runs at about 4.4 V. Set the supply to about 5.0 V. In WLED, make output 1 eleven pixels long, and shift `tools/blade_show.py` by one pixel.

### 74AHCT125 wiring (SN74AHCT125N, DIP-14)

Use the "T" variant (AHCT/HCT). It runs on 5 V and accepts 3.3 V as a valid high. Don't use a plain 74HC125/74AHC125, or a "bi-directional" BSS138 or TXS0108E module: the plain chips have the same threshold problem as the LEDs, and the modules round off or mishandle the 800 kHz edges.

One channel, for the blade on GPIO 16:

| Pin | Name | Connect to |
|---|---|---|
| 14 | VCC | +5 V from the LED supply |
| 7 | GND | GND, shared with the controller and the blade |
| 1 | 1OE | GND (active-low enable, so channel 1 is always on) |
| 2 | 1A | Controller data output GPIO 16 |
| 3 | 1Y | Blade `IN` data |

```
                      SN74AHCT125N (top view)
                       ┌─────┬──┬─────┐
          GND ──── 1OE │1    └──┘   14│ VCC ──── +5 V (+100 nF to GND)
       GPIO16 ────  1A │2           13│ 4OE
  blade IN data ──  1Y │3           12│ 4A
                   2OE │4           11│ 4Y
                    2A │5           10│ 3OE
                    2Y │6            9│ 3A
          GND ──── GND │7            8│ 3Y
                       └──────────────┘
```

All four controller outputs, so the strip gets shifted too:

| Channel | OE | A (in) | Y (out) | Controller output |
|---|---|---|---|---|
| 1 | 1 | 2 | 3 | GPIO 16 |
| 2 | 4 | 5 | 6 | GPIO 12 |
| 3 | 10 | 9 | 8 | GPIO 4 |
| 4 | 13 | 12 | 11 | GPIO 2 |

Notes:
- Put a 100 nF capacitor directly across pins 14 and 7.
- Tie every OE pin you use to GND. On an unused channel, tie OE to +5 V and A to GND so nothing floats.
- Keep the chip close to the controller, with short wires from the GPIO pins to the A inputs. The long cable runs from the Y outputs.
- No extra series resistor is needed for the blade: R1 (33 Ω) on the blade's `IN` already damps the line.
- Afterwards, set the supply back to about 5.0–5.2 V. The strip and the blade should then both work without voltage tuning.

This also answers the README TODO "Confirm the controller's data voltage on the chosen port": GPIO 16 on this Gledopto drives 3.3 V logic as far as WS281x chips are concerned.

## Follow-up 2026-11-21: level shifter installed, blade works

**Result:** with an SN74AHCT125N on GPIO 16 and the supply at about 5.2 V, a fresh blade animates fully: all 12 0805s and all 6 filaments, at the full frame rate. The level shifter fixes the data problem.

What went wrong on the way, so it isn't repeated:
- **The hot chip was caused by the reversed supply, not by the blobs.** The unused channels are blobbed: pins 4–7 to GND, 8–14 to +5 V. With correct polarity this is safe. Channel 2 is enabled with its input low, so 2Y drives low into GND. Channels 3 and 4 are disabled with their inputs high, so 3Y and 4Y are switched off and may touch +5 V. With reversed polarity, though, the blobs turn the fault into extra shorts. The blobs were removed once and then put back (unused inputs should not float). After soldering, always check that pin 3 has no continuity to pins 4, 7 or 14.
- **+5V and GND were swapped between the chip board and the blade.** This was the same "reversed" XH cable problem as before. The tell-tale signs were negative readings and the blade `IN` reading −5.2 V (black on G, red on 5V). The first chip and the first blade both ran reversed for a while and are considered suspect. That blade showed only U1 steadily lit, i.e. latched garbage.
- **The Gledopto has a relay on GPIO 18** that cuts LED power when WLED is off. If the outputs read 0 V, check whether WLED is on before suspecting a fault. To measure with power on but the data quiet, turn WLED on with an all-black color.
- **For a DC check of the shifter,** temporarily set WLED output 1 to type 40 "On/Off" (1 pixel). White makes GPIO 16 a steady high, black a steady low. Pin 2 should then switch between 3.3 V and 0 V, and pin 3 between 5 V and 0 V.

Before every power-up, check at the blade cable: black probe on **G**, red on **5V**, expect about +5 V.

**Four blades chained through the shifter work:** with output 1 set to 40 pixels and `tools/blade_show.py --blades 4`, all four blades animate as expected at about 5.2 V.

Decisions and open points:
- The strip stays wired directly to the controller, without the shifter, at about 4.6 V. The shifter is only part of the blade setup. When switching setups, adjust the supply voltage first, then load the matching WLED config.
- The first chip, the one that ran on the reversed supply, has not been re-tested. Treat it as a spare of unknown condition.

## Follow-up 2026-11-21 (evening): random flashes on the chained blades

Symptom: with four blades through the shifter, every animation looks jittery, like "paparazzi" flashes. All four blades flash in sync, on both the 0805s and the filaments. This happens even with WLED's own Breathe effect, which runs on the controller with no streaming involved.

What was tested:

| Test | Result | Conclusion |
|---|---|---|
| Ping Mac → controller | avg 38 ms, max 108 ms, ±30 ms. Controller on Wi-Fi at −72 dBm (Ethernet not connected) | Wi-Fi jitter is real, and it hurts streamed shows. It is not the cause of the flashes. |
| WLED built-in Breathe (local) | same flashes | not the network, not the show script |
| Refresh limited to 50 fps (`hw.led.fps`, was 0 = unlimited, about 210 fps) | no change | not the refresh rate (kept at 50) |
| Breathe at brightness 50 instead of 255 | no change; looked equally bright | Not power or ABL. At 255, the limiter had already cut output to about 17%, because the estimate included 90 unconnected pixels on GPIO 12/4/2. |
| Unused outputs GPIO 12/4/2 removed | no change | not RMT load (kept removed for the blade setup) |
| Timing type 27 (APA106) | all LEDs stuck at max | wrong timing for these chips |
| Timing type 24 (400 kHz), with the shifter | all LEDs stuck white | the chips run in 800 kHz mode (SET floating); type 22 is correct |
| Static black | perfectly dark | Expected even with errors: extra or missed bits shift zeros into zeros. |
| Static: 0805s full, filaments set to 0 | everything flashes, filaments included | Garbled data reaches U1 of blade 1, and the corruption propagates down the whole chain. |
| Unused shifter channels tied again (blobs) | no change, chip stays cool | not floating inputs |

**Hypothesis at the time (superseded on 2026-11-24, see below): reflections on the data cable.** The 74AHCT125 output edges are only a few ns. On the unterminated cable to blade 1, they ring and look like extra pulses to U1. That causes bit slips, so the whole chain flashes, while all-zero frames stay dark. The 33 Ω R1 on the blade is too small, and it sits at the receiving end.

Next steps:
1. **Fit a 330 Ω resistor** (220–470 Ω works) in series directly at the shifter output, pin 3, before the wire to blade 1. A resistor assortment has been ordered.
2. **Mount the shifter right at blade 1's `IN`,** so the pin 3 to blade wire is a few cm. Put the long run on the input side, from IO16 to pin 2. Run GND alongside data, twisted.
3. Re-test with WLED Breathe (fx 2, speed 40, white, brightness 128). Then use a static "0805s full, filaments off" frame: it must be rock steady, with the filaments dark.
4. Optional, for smooth streamed shows: connect the controller by Ethernet (already configured in WLED, `eth.type` 13), and the Mac too if possible.
5. If the flashes persist after 1–2, consider a WLED build with WS2811-specific 800 kHz timing (shorter T0H/T1H) as a custom firmware.

## Follow-up 2026-11-24: 330 Ω fitted, blades dark, controller outputs faulty

**Result:** after fitting the 330 Ω at pin 3, all four blades stayed completely dark. They also stayed dark with the resistor bypassed. The fault is upstream of the shifter: **the controller's data outputs only reach about 2.1 V when high.** The SN74AHCT125N needs at least 2.0 V for a guaranteed high, and it did not switch on this signal.

The controller is a Gledopto GL-C-618WL "Elite 4D-EXMU". Product listings say it has an onboard TI level shifter. For the same on/off test on this model, WLED forum advice expects **"< 1V off and > 4V on"** ([thread](https://wled.discourse.group/t/gledopto-gl-c-618wl-output-issue/15175)). The official manual could not be read online. **A warranty claim was sent to the manufacturer on 2026-11-24.** Waiting for their answer.

What was tested, in order:

| Test | Measured | Conclusion |
|---|---|---|
| Breathe, 330 Ω at pin 3 | all blades dark, chip cold | — |
| WLED state | on, relay closed, 40 px sent at 50 fps | the controller is sending |
| Power, AC on (black probe on pin 7 or GND) | pin 14 +5.2 V, pin 1 0 V, blade 1 IN +5.2 V | supply and polarity OK |
| Continuity, AC off | pin 3 ↔ blade 1 DATA IN about 333 Ω. No continuity from pin 3 to pins 2, 4 or 14, or from blade DATA IN to GND. IO16 ↔ pin 2 and controller GND ↔ pin 7 OK. | wiring correct |
| Blade PCB (KiCad) | J1 DATA goes only through R1 (33 Ω) to U1 DIN. No pull-down, no capacitor. | the series resistor alone can't block the signal |
| Resistor bypassed with a jumper | still dark | not the resistor |
| Continuous data (1000 px, so the line is busy about 100% of the time), DC average | pin 2 0.73 V, pin 3 0.18 V, blade 1 IN 5 mV, blade 1 OUT 5 mV | the shifter output is hardly switching |
| Chip swapped (jumper in, blade 1 connected) | pin 2 2 V, pin 3 2 V; chip burning hot in the on/off test | see "Hot chips" below |
| Socket empty, continuity between all neighbouring pins | clear, no bridges | not a solder bridge |
| Fresh chip, 330 Ω in, on/off test (5 s high / 5 s low) | chip stays cool. Pin 2 0 / 2.1 V. Pin 3 0 / ≤ 0.31 V. Blade 1 DATA IN 0 V. | the input high is too low for the chip |
| Controller terminals, measured to controller GND | IO16 0 / 2.1 V. Controller GND ↔ pin 7 0 V. Pin 7 ↔ pin 14 5.05 V. | the problem is the controller output, not the wiring or ground |
| IO4 terminal, nothing connected | 0 / 2.1 V | the controller's output stage is faulty, on more than one output |

**Looking back, this explains the earlier problems:**
- The strip was dark at 5.34 V and only worked at about 4.6 V. With a real 5 V data signal it should work at the full supply voltage.
- The blade's data threshold trouble on 11-19.
- Probably the "paparazzi" flashes on 11-21. A high level of about 2–3 V sits right at the 74AHCT125's 2.0 V threshold, so some bits were misread. Cable ringing was not the main cause.
- Today's total darkness: the output dropped further, to 2.1 V.

It is unknown whether the outputs were ever correct. There is no clean measurement from before today.

**Hot chips (lessons):**
- **Two shifter chips got burning hot today.** Both times, the jumper was bypassing the 330 Ω and blade 1 was connected. The first time was with a data stream. The second time, the on/off test config was still loaded at power-up, so WLED booted "on" in its default orange and drove GPIO 16 steadily high.
- **With the 330 Ω in place, a fresh chip stayed cool** under the same test. Something on the blade 1 side loads the shifter output heavily when the blade has power. Possibly U1's DIN on blade 1 is damaged: that input was hot-plugged and touched to V+ several times. This is not confirmed.
- **Keep the 330 Ω at pin 3 permanently.** It also limits the output current to about 15 mA.
- **Plug and unplug data cables only with the AC off.**
- **Never leave an on/off test config in place across a power cycle.** The controller now boots switched off (`def.on: false`).

**Shifter chips (5 × SN74AHCT125N):**

| # | History | Status |
|---|---|---|
| 1 | Ran on a reversed supply on 11-21 | unknown |
| 2 | In use 11-21 → 11-24 morning, drove the 4 blades | probably OK (it only lacked a proper input), not verified |
| 3 | Burned hot twice on 11-24 | suspect, keep separate |
| 4 | In the socket now; stayed cool in the on/off test | probably OK |
| 5 | Unused | fresh |

**Blades:** blade 1 is suspect, because its input may load the line. Blades 2–4 have not been tested on their own.

**Next steps:**
1. **Wait for Gledopto's answer** to the warranty claim.
2. **Before connecting anything to any controller** (replacement or not), run the on/off test with nothing connected to the outputs. Expect more than 4 V high and less than 1 V low on a Gledopto with an onboard shifter, or 3.3 V / 0 V on a raw ESP32 GPIO.
3. **If the claim is refused:**
   - drive the 74AHCT125 from the ESP32-S3 dev board running WLED (3.3 V in, 5 V out, as the chip is designed for), or
   - open the Gledopto and look at its level shifter: read the chip marking and measure its supply pin.
4. **Sort the parts, with no blade connected:**
   - Test each chip on its own. Pin 2 pulled to +5 V through 10 kΩ should give pin 3 at about 5 V; pin 2 to GND should give 0 V.
   - Then compare blade 1 against another blade in the first position, with the 330 Ω in.
5. **With a controller that gives a real 5 V signal,** the blades may not need the external shifter at all. Test one blade directly, with the 330 Ω in series, at 5.0–5.2 V. Also try the strip at its normal voltage.
6. **Then the flicker test:**
   - Breathe (fx 2, sx 40, white, bri 128)
   - a static frame with the 0805s full and the filaments off
   - `tools/chain_show.py --blades 4`

**Test payloads** are in `wled_backup/2026-11-24_test_payloads/`. POST them to `/json/cfg`, for example:

```
curl -X POST http://192.168.0.136/json/cfg -H 'Content-Type: application/json' \
     --data @wled_backup/2026-11-24_test_payloads/onoff_test_gpio16_gpio4.json
```

- `onoff_test_gpio16_gpio4.json`: GPIO 16 and GPIO 4 as type 40 "On/Off". Set high with `{"on":true,"bri":255,"seg":[{"id":0,"start":0,"stop":2,"fx":0,"col":[[255,255,255]],"on":true}]}` and low with `{"seg":[{"id":0,"on":false}]}`. Setting the color to black did not reliably stick; switching the segment's `on` does.
- `continuous_data_1000px.json`: 1000 pixels on GPIO 16, so the data line is busy almost all the time. A DC meter then reads about a third of the high level: about 1 V on a 3.3 V signal, about 1.6 V on a 5 V signal.
- `blade_40px_gpio16_safe_boot.json`: the normal blade setup (see below).

## Controller state at the end of the session (2026-11-24)

- **WLED is off.** The config is the blade setup: one output, GPIO 16, 40 pixels (4 blades), WS281x type 22, RGB order, 1200 mA limit, refresh limited to 50 fps. GPIO 12/4/2 are removed. This is `wled_backup/2026-11-24_test_payloads/blade_40px_gpio16_safe_boot.json`.
- **Boot behaviour:** `def.on: false`, `def.ps: 0`. The controller starts switched off, with the relay open, and without the strip's boot preset. Earlier, every power-up loaded preset 1 "FreqpixelsRED", which is sound-reactive and looks dark on the blades.
- **Supply:** about 5.0 V.
- **Shifter board:** chip #4 in the socket. The 330 Ω goes from pin 3 to blade 1 DATA IN, and the jumper is removed.
- **Show:** `tools/chain_show.py` is the chained-blade show (`--blades 4`; `--scene NAME` loops one scene; `--list`). It is built around the board's groups: the rack D12–D15, the rails D11/D16, and the 0805 trios hilt/row/lead/tip. It can't be judged fairly until the data signal is fixed.
- **Back to the strip:** set the supply to about 4.6 V first. Then upload `wled_backup/2026-11-08_strip_default/cfg.json`, which restores all four outputs and boot preset 1. Reboot, then load preset 1 "FreqpixelsRED". The strip stays without the shifter. It runs on the same weak outputs, so it may fail if they get worse.
- **Partial config changes:** any POST to `/json/cfg` without `hw.led.fps` resets the refresh limit to 0. That even happens with a post that only changes `def`. Always include `"hw":{"led":{"fps":50,...}}`.

## Follow-up 2026-11-27: fresh ESP32 dev board as the blade controller

The Gledopto stays on the LED strip. The blades move to a bare Elegoo ESP32 dev board (ESP32-WROOM-32, chip ESP32-D0WD-V3, 4 MB flash, CP2102 USB, MAC `20:50:0d:d0:e9:88`).

**Flashing:** WLED 16.0.1 with esptool. Release `.bin` files hold only the app, so a blank chip also needs a bootloader and a partition table. Both come from the `bin/boot/` folder of the `wled/WLED-WebInstaller` repo:

```
esptool --port /dev/cu.usbserial-0001 erase-flash
esptool --port /dev/cu.usbserial-0001 --baud 460800 write-flash --flash-mode dio --flash-size 4MB \
  0x1000 bootloader_esp32_8m.bin 0x8000 partitions_c3_4m.bin 0x10000 WLED_16.0.1_ESP32.bin
```

**Network:** on Wi-Fi (Vodafone-6540) at 192.168.0.154, signal about −72 dBm. The connection keeps dropping. Opening the USB serial port restarts the board. WLED also takes JSON state commands over serial at 115200 baud (for example `{"seg":[{"id":0,"on":true}]}`), which works without Wi-Fi.

**Config:** WLED 16 on a bare ESP32 already defaults to GPIO 16. The stock config is saved in `wled_backup/2026-11-27_esp32_devboard_stock/cfg.json`. The board is currently set to the On/Off test: GPIO 16, type 40, 1 px, `def.on` false.

**Test 1, bare output (nothing connected), GPIO 16 (printed as `RX2`) to GND:** 0 V → **3.22 V** → 0 V. The output is healthy. The same meter and the same steady on/off method gave only 2.1 V on the Gledopto's IO16 and IO4. That confirms the Gledopto's low output was a real fault, not an averaging error.

**Wiring:** ESP32 GPIO 16 to shifter pin 2. ESP32 GND to shifter pin 7 and the power supply's ground. The ESP32 runs on USB power only. Never connect the supply's +5 V to the ESP32's 5V/VIN pin while USB is plugged in. This board has no relay, so the blades stay powered until the supply is switched off.

**Test 2, shifter without a blade (supply 5.0–5.2 V, steady on/off signal):** pin 2 read 0 → about 3.2 V → 0, and pin 3 (before the 330 Ω) read 0 → about 5 V → 0. The chip stayed cool. Pass.

**Test 3, one fresh blade (not blade 1)** with the `blade_40px_gpio16_safe_boot.json` config (40 px, GPIO 16, type 22, fps 50, boots off), running Breathe: **the blade breathes smoothly.** The chip stays cool.
- Each WS2811 on the blade drives **3 white LEDs** on its R, G and B outputs. A red test colour lights only 1 of the 3 LEDs per chip. Use **white (255,255,255)** for blade tests.
- One blade has 10 chips, so it uses 10 px. The 40 px config covers four blades.

**USB and Wi-Fi reliability:**
- The board's Wi-Fi link dropped repeatedly.
- The USB link to the Mac (through a hub) dropped twice.
- Control therefore goes over USB serial, using `tools/wled_serial_daemon.py`. It keeps the port open, sends each line you append to `<dir>/wled_cmd.txt`, logs to `<dir>/wled_serial.log`, and after a dropout reconnects and resends the last state.
- Run it with `python tools/wled_serial_daemon.py <dir>` (it needs `pyserial`; `pip install esptool` brings it in).
- Next time, plug the ESP32 straight into the Mac, not through the hub, and/or try another USB-C cable.

**Next session:**
1. Chain four blades (supply off while plugging, straight-through cables, without blade 1). Run white Breathe and watch at least a minute for the old random flashes.
2. If the chain is clean, run `tools/chain_show.py` against the new controller (192.168.0.154, or over serial if Wi-Fi is still unreliable).
3. Test blade 1 on its own, since its data input may be damaged.
4. Sort the remaining shifter chips (see the chip inventory above).
5. Optional: fix the Wi-Fi. Move the board closer to the router or add an external antenna module. The Mac and the old Gledopto use the same network.

**Show test (same day):** `tools/chain_show.py --blades 1` streamed to the single blade **over USB serial** (Adalight), with no Wi-Fi involved. All scenes played smoothly as designed. The only flashes were the intended ones (the overload strobes and the neon glitches); there were no random ones. Both show scripts now take `--serial /dev/cu.usbserial-0001` (shared code in `tools/wled_out.py`). Without it they still stream UDP over Wi-Fi to `--host`. The serial helper `tools/wled_serial_daemon.py` and the show scripts both need the port, so run only one at a time.

**Deployment power (planned):** a USB-C PD trigger board (5-pack ordered), locked to 5 V, feeds the 5 V rail directly to the shifter, the blades (1000 µF bulk cap, fuse about 3 A) and the ESP32's 5V pin. Set WLED's current limit to about 2.4 A for a 5 V / 3 A charger. Measure the trigger board's output before connecting anything: the DIP switch can select up to 20 V. Don't plug USB into the ESP32's own port while its 5V pin is fed from the rail.

## Follow-up 2026-11-30: USB-C power only (PD trigger board at 5 V)

**Setup:**
- A trigger board, DIP switch locked at 5 V, feeds the +5 V/GND rail: shifter pins 14 and 7, blade 1, ESP32 VIN and GND.
- The ESP32's USB is unplugged.
- One blade.

**ESP32 VIN pin:** on Mac USB alone it reads **5.06 V**, so this dev board has **no diode** between USB VBUS and VIN. Only feed VIN from the rail while USB is unplugged. For updates over USB, disconnect the VIN wire first.

| Test | Blade input | ESP32 VIN | Notes |
|---|---|---|---|
| Lab supply replaced by the trigger board, ESP32 on Mac USB, white Breathe | 5.15–5.22 V | — | smooth, chip cool. Show over Wi-Fi and over USB serial both fine |
| Everything on the trigger board, white Breathe (over Wi-Fi) | 5.15 V | 5.15 V | boots and joins Wi-Fi in about 30 s, smooth |
| Full white, bri 255, 10 px (about 0.6 A blade + ESP32) | **4.95 V** | — | no restart, no flicker |

**Current limiter pitfall:** with 40 px configured but only one blade connected, WLED's current limiter (1200 mA per output) counts all 40 px and dims everything to about half. For a single-blade full-power test, shrink the segment to 0–10.

**Voltage drop:** 0.2 V at about 0.65 A means about **0.3 Ω** in total (charger, cable, trigger board, wires, connectors). Scaled to four blades at full white (about 2.3 A), that would be about 0.7 V, leaving about 4.45 V at the blades. That is below the 74AHCT125's 4.5 V minimum. Before the chain:
- measure the drop at the trigger board's output during full white, to see whether it comes from the charger side or the wiring
- keep the rail wires short
- cap WLED's current limit so the blades never reach full white together

**Standalone boot animation (2026-11-30).** The ESP32 now starts a playlist by itself at every power-up. The backup is in `wled_backup/2026-11-30_esp32_blade_loop/` (`cfg.json` and `presets.json`). Restore it with `/upload` as in the strip procedure, plus a reboot.

| Preset | Effect | Notes |
|---|---|---|
| 1 Blade Breathe | Breathe (fx 2) | sx 90 |
| 2 Blade Wipe | Wipe (fx 3) | sx 60. Fills the chain in data order, so it shows whether every blade gets data |
| 3 Blade Scanner | Scanner (fx 40) | sx 70, ix 200 |
| 4 Blade Meteor | Meteor (fx 76) | sx 90, ix 160 |
| **10 Blade Loop** | playlist 1→2→3→4 | 20 s each, 1.5 s transition, repeats forever |

- All presets use white with palette 2 ("Color 1"), so every channel lights.
- All presets use segment 0–40 (four blades) at bri 128.
- No strobe, lightning or sparkle effects, so any random flash is a real fault.

Boot settings: `def` ps 10, on true, bri 128. The current limit is **1500 mA**, both the overall limit and the per-output limit; it was 850 mA, and that was what halved the first full-power test. fps 50.

Saving a playlist through the JSON API needs `"o":true`: `{"psave":10,"n":"…","o":true,"playlist":{…}}`. Without it, WLED stores the current state instead.

**Four blades (2026-11-30):** the chain of four works on USB-C power with the Blade Loop playlist.

**Full show on the ESP32 (2026-11-30):** `chain_show.py` is ported to a WLED effect, "Blade Show" (the `firmware/` folder; see `firmware/README.md`).
- Built from WLED 16.0.1 with the `blade_show` usermod and flashed over Wi-Fi (OTA).
- It is effect 142, preset 11, and the **boot preset**. The board starts the show by itself at power-up.
- WLED colour gamma is now off, because the effect applies its own gamma 2.2.
- Port check (`firmware/test/run_test.sh`): every scene matches the Python show within ±2 counts. The only differences are one-frame shifts where a frame lands exactly on an event boundary, plus the random scenes, whose averages match.
- Backup: `wled_backup/2026-11-30_esp32_blade_show/`.
