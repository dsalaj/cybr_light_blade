# Light Blade firmware: WLED + "Blade Show" effect

`tools/chain_show.py` ported to C++ as a WLED effect, so the full show runs on the ESP32 by itself. No computer streaming is needed.

| Path | What |
|---|---|
| `usermods/blade_show/` | the usermod: registers effect **"Blade Show"** |
| `platformio_override.ini` | build profile: the official `esp32dev` release plus `blade_show` |
| `bin/WLED_16.0.1_ESP32_blade_show.bin` | built firmware (app only), WLED 16.0.1 |
| `test/` | host-side test: compares the C++ effect with the Python show frame by frame (`./test/run_test.sh`) |

## The effect

- **Blades** = segment length / 10. Up to 12 blades (120 px).
- **Speed** slider: 128 = real time.
- **Filaments** slider: 140 = 0.55, the same as the script's `--fil-gain`.
- **Scene** slider: 0 = full show, otherwise one scene on loop (1 breath … 10 dark).
- The show draws fresh random events for every scene, so constellation glints and neon glitches change every loop.
- **WLED colour gamma must be off** (`cfg light.gc.col = 1.0`, or untick it in LED Preferences). The effect applies gamma 2.2 itself, like the script.
- The effect ID is assigned at boot. It is **142** in this build and may change with other WLED versions or usermods. Presets store the number, so check `/json/eff` after a firmware change.

The board's current setup is backed up in `wled_backup/2026-11-30_esp32_blade_show/`:
- preset 11 "Blade Show" is the boot preset (on, brightness 128)
- preset 10 "Blade Loop" is the calm diagnostic playlist
- current limit 1500 mA, fps 50

## Build

```sh
git clone --depth 1 --branch v16.0.1 https://github.com/wled/WLED.git wled-src
cd wled-src
ln -s <repo>/firmware/usermods/blade_show usermods/blade_show
cp <repo>/firmware/platformio_override.ini .
npm ci
pip install platformio
PLATFORMIO_CORE_DIR=<some private dir> pio run -e esp32dev_blade
# -> build_output/release/WLED_16.0.1_ESP32.bin
```

Use a separate `PLATFORMIO_CORE_DIR`. WLED needs Tasmota's `espressif32` platform, and installing it into the global `~/.platformio` adds an unversioned `espressif32` that other projects would then pick up.

## Flash

- **Over Wi-Fi (OTA), as used on 2026-11-30:**
  ```sh
  curl -F "update=@WLED_16.0.1_ESP32_blade_show.bin" http://192.168.0.154/update
  ```
  - The release name stays "ESP32", so WLED's release check passes.
  - Settings and presets are kept.
  - If the upload fails, the old firmware keeps running.
- **Over USB, on a blank chip:** see `docs/bench_test_2026-11-19.md`, follow-up 2026-11-27. Flash the bootloader and partitions, then this `.bin` at `0x10000`.
  - **Unplug the ESP32's VIN wire from the 5 V rail before plugging in USB.** This dev board has no diode between USB and VIN.
