# Wi-Fi power and bench testing on OpenWrt 25.12

## Edit the power tables

| File | What to edit |
| --- | --- |
| `*-rates.csv` | Limits by channel, legacy rate, bandwidth/MCS or HE resource unit/MCS. For example, `bw80_m7_dbm` is the 80 MHz MCS 7 limit. |
| `*-paths.csv` | Limits by channel, TX chains and spatial streams, including beamforming. For example, `bw80_bf_4t2ss_dbm` is the 80 MHz beamforming limit for four TX chains and two streams. |

Edit the power cells in **dBm**, from 0 to 31.5 in steps of 0.5 dB. Keep
the column names and channel rows.

### Power table conversion

The generator encodes half-dBm values for mt76. It uses the lowest
applicable CSV limit across a 2.4 GHz primary channel and its possible
HT40 centers, maps bandwidth/MCS and HE RU entries, and applies
per-chain ceilings to normal and beamforming paths. It subtracts
`10 × log10(N)` from the aggregate ceiling for `N` TX chains, rounding
the subtraction up to the next 0.5 dB. Bandwidth rows use MCS 0–9 and
HE RU rows carry HE MCS 0–11. The driver shares one slot for HT40 MCS32
and VHT40 MCS8, so the generator takes the lower limit. Where the firmware omits a beamforming path slot, the generator
adds padding so subsequent TX-chain entries stay aligned.

US, CA and CE are bench profiles. New configurations start in US.
The driver selects US or CA by country code and CE automatically for
countries in the ETSI regulatory region. Set the actual country code,
for example DE for Germany. In `iw reg get`, `DFS-ETSI` identifies the
regulatory region used for profile selection.

| Profile | 2.4 GHz | 5 GHz |
| --- | --- | --- |
| US, CA | 1–11 | 36–48, 149–165 |
| CE (ETSI) | 1–13 | 36–48 (indoor) |
| Fallback | 1–11 | 36–48 |

The kernel regulatory rules further limit channels and widths. The
fallback uses the common channels and the lowest power limits of all
three profiles. The CE bench ceiling uses nominal 5 dBi antenna gain,
15 dBm aggregate conducted power on 2.4 GHz and 18 dBm on 5 GHz, with
an additional 6.5 dB reduction for beamforming. The generator applies
these ceilings to the CSV values. Conducted RF measurements and
certification review are pending.

DFS operation remains disabled in the current profiles, which exclude
channels 52–64 and 100–144.

For a change to the market/channel envelope, update `power-limits.py`
and the affected CSV rows together. Build from the OpenWrt root with
`make -j8` to generate and apply the updated DTS tables. Use the complete
new image with matching mt76 release r7.

To generate or check the DTS include locally, run from this directory:

```sh
python3 power-limits.py --output /tmp/wifi-power.dtsi
python3 power-limits.py --check --output /tmp/wifi-power.dtsi
```

To convert supplied SKU data files to CSV in a new directory:

```sh
python3 power-limits.py --import-mtk /path/to/sku-tables --data-dir "$(mktemp -d)"
```

Supply `mt7986-sku.{FCC,IC,CE}.dat` and
`mt7986-sku-bf.{FCC,IC,CE}.dat` in the input directory.

## Run a bench test

### Change country, channel, width and requested power

Use `uci show wireless` and `iw dev` to check the radio, PHY and interface
names. This example tests US channel 36 at 80 MHz with the 2.4 GHz AP off.
Use `MARKET=CA` for the Canadian bench test or an actual ETSI
country such as `MARKET=DE` for testing in Germany.

```sh
cp -p /etc/config/wireless /tmp/wireless.before
iw reg get > /tmp/reg.before
MARKET=US
wifi down
iw reg set "$MARKET"
uci set wireless.radio0.country="$MARKET"
uci set wireless.radio1.country="$MARKET"
uci set wireless.default_radio0.disabled=1
uci set wireless.default_radio1.disabled=0
uci set wireless.radio1.channel=36
uci set wireless.radio1.htmode=HE80
wifi up
iw reg get
iw dev
```

Repeat `iw dev` once the AP is up. Expect the selected country in
`iw reg get` and channel 36 at 80 MHz in `iw dev`. For a 2.4 GHz run,
enable `default_radio0`, disable `default_radio1`, set `radio0.channel=6`
and `radio0.htmode=HE20` with `uci set`, then run `wifi up`. Substitute
the active PHY and interface from `iw dev` in the power commands.

```sh
iw phy phy1 set txpower limit 1000
iw dev phy1-ap0 info
iw phy phy1 set txpower auto
```

`1000` mBm requests a 10 dBm cap immediately. `auto` clears it. To apply a
10 dBm request through UCI, use `uci set wireless.radio1.txpower=10` and
`wifi up`. Use `wifi up` after the UCI country, channel, width or power
changes to apply the configuration and bring the radios back up.
Use `uci commit wireless` only to save settings across reboot.

### Check the firmware tables

With the AP up on the test channel, capture the rates and paths on OpenWrt.
Use the PHY shown by `iw dev`. The image needs kernel and mac80211 debugfs.

```sh
grep -q ' /sys/kernel/debug debugfs ' /proc/mounts || mount -t debugfs debugfs /sys/kernel/debug
RF=/sys/kernel/debug/ieee80211/phy1/mt76
cat "$RF/txpower_sku" > /tmp/rates.txt
cat "$RF/txpower_path" > /tmp/paths.txt
```

Copy both captures to the PC beside the converter and the tested build's CSVs.
Select the corresponding profile for each capture. For example, with an
ETSI country selected on channel 36:

```sh
python3 power-limits.py --verify-readback CE 5g 36 rates.txt paths.txt
```

Pass `US`, `CA` or `CE` for the corresponding capture, with the band
(`2g` or `5g`) and channel shown in the rate-table header. `CE` is the
CSV profile name. For country configuration use the actual country code.
The verifier checks the supported rows against the generated ceilings.
Its inputs are firmware half-dBm counts. Record
the country, primary channel, width and readback for each enabled
channel in all three bench profiles. Run `iw phy phy1 channels` after
each country change, using the actual PHY name, and check the allowed
channels against the profile table above. Inspect the firmware tables
after Wi-Fi reload. Measure conducted power separately.

Restore the saved config and regulatory setting.

```sh
wifi down
uci revert wireless
original_country=$(awk '/^country / { sub(/:$/, "", $2); print $2; exit }' /tmp/reg.before)
[ -z "$original_country" ] || iw reg set "$original_country"
cp -p /tmp/wireless.before /etc/config/wireless && wifi up
```

### Send a short controlled TX burst

Use the conducted or shielded fixture with the analyzer armed. This
5 GHz smoke test uses channel 36, 20 MHz, and OFDM rate index 0. The
factory wrapper creates a monitor interface and enters testmode. Run
from the wired console with the bench profile selected and testmode off.

```sh
(
    set -e
    PHY=$(mt76-calibrate radios | awk '$1 == "5" && $2 == "GHz:" { print $3 }')
    test -n "$PHY"
    trap 'iwpriv rax0 set ATE=ATESTOP; wifi up' EXIT
    wifi down
    iwpriv rax0 set ATE=ATESTART
    mt76-test "$PHY" set tx_count=1000 tx_length=1024 \
        tx_rate_mode=ofdm tx_rate_idx=0 tx_rate_nss=1 state=tx_frames
    sleep 2
    mt76-test "$PHY" dump stats
    mt76-test "$PHY" set state=idle
)
```

Expect `tx_pending=0` and `tx_done=1000` when the burst has finished.
The counters confirm frame completion. Use the analyzer to confirm RF
output and modulation. For comparative or certification measurements,
use the lab-agreed mode, duty cycle, power, chain mask and beamforming
settings. Check normal AP-mode power separately using the profile and
readback steps above.

## Measure conducted TX power

Use the same calibrated unit and RF routing where possible. Record the
full Factory hash and keep a copy of the calibration before changing
firmware. On a calibrated unit, `mt76-calibrate verify`
compares the loaded EEPROM with Factory, checks the calibration flags
and prints the partition hash. See [the calibration guide](calibration.md)
for the save and verification procedure.

```sh
factory=$(awk 'tolower($4) == "\"factory\"" { sub(/:$/, "", $1); print $1 }' /proc/mtd)
test -n "$factory" &&
    (set -C; cat "/dev/$factory" > /tmp/factory-before-rf-test.bin) &&
    sha256sum /tmp/factory-before-rf-test.bin
```

Copy the dump to the test PC before changing firmware. Use a separate
filename for each unit and firmware version.

Match country, primary/center channel, width, MCS, streams, active
chains, beamforming and duty cycle using the lab's approved
traffic and measurement setup. Verify the transmitted mode with the analyzer.
Take at least three samples. Correct each port by adding its measured path
loss in dB to the instrument reading in dBm. Sum port powers in mW for an
aggregate result.

Record one row per firmware version and matched test point. Keep the
software readbacks and analyzer measurements in separate columns.

| Firmware version | Market, channel, width | Rate/MCS, streams, chains, BF, duty | Requested power (dBm) | Firmware readback (dBm) | Analyzer reading (dBm) and path loss (dB) | Corrected conducted power (dBm) | Difference, spread, tolerance (dB) |
| --- | --- | --- | --- | --- | --- | --- | --- |

## Prepare for certification review

See [FCC equipment change rules](https://www.ecfr.gov/current/title-47/section-2.1043) and [ISED RSP-100](https://ised-isde.canada.ca/site/spectrum-management-telecommunications/en/devices-and-equipment/radio-standards-procedures-rsp/rsp-100-certification-radio-apparatus-and-broadcasting-equipment).
For CE, see the [EU 2.4 GHz spectrum conditions](https://eur-lex.europa.eu/eli/dec_impl/2025/105/oj),
[5 GHz WAS/RLAN conditions](https://eur-lex.europa.eu/eli/dec_impl/2022/179/oj)
and the [Radio Equipment Directive](https://eur-lex.europa.eu/eli/dir/2014/53/oj).
Check the final antenna assembly, conducted output, EIRP, PSD and band
edges against the applicable test plan. Confirm the release requirements
and DFS scope with the certification team.
