# Openwrt-25.12 Wi-Fi power and bench testing on MTK platform

## Edit the power tables

| File | What to edit |
| --- | --- |
| `*-rates.csv` | Limits by channel, legacy rate, bandwidth/MCS or HE resource unit/MCS. For example, `bw80_m7_dbm` is the 80 MHz MCS 7 limit. |
| `*-paths.csv` | Limits by channel, TX chains and spatial streams, including beamforming. For example, `bw80_bf_4t2ss_dbm` is the 80 MHz beamforming limit for four TX chains and two streams. |

Edit the power cells in **dBm**, from 0 to 31.5 in steps of 0.5 dB.

## Run a bench test

### Change country, channel, width and requested power

On OpenWrt, use `uci show wireless` and `iw dev` to check the radio and PHY
names. This example tests US channel 36 at 80 MHz with the 2.4 GHz AP off.
Use `MARKET=CA` for the shielded Canadian comparison.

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
wifi reload
iw reg get
iw dev
```

Expect the selected country and channel 36 at 80 MHz. For a 2.4 GHz run,
enable `default_radio0`, disable `default_radio1`, set `radio0.channel=6`
and `radio0.htmode=HE20` with `uci set`, then run `wifi reload`.

```sh
iw phy phy1 set txpower limit 1000
iw dev phy1-ap0 info
iw phy phy1 set txpower auto
```

`1000` mBm requests a 10 dBm cap immediately. `auto` clears it. To apply a
10 dBm request on reload, use `uci set wireless.radio1.txpower=10` and
`wifi reload`. Country, channel, width and UCI power take effect on reload.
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

```sh
python3 power-limits.py --verify-readback US 5g 36 rates.txt paths.txt
```

Use the actual market, band (`2g` or `5g`) and primary channel. A pass means
the complete capture is at or below the generated ceilings. Record the
country, actual width and readback for each enabled primary channel in both
markets. The firmware reports half-dBm counts. Measure conducted power
separately.

Restore the saved config and regulatory setting from the wired console.

```sh
wifi down
uci revert wireless
original_country=$(awk '/^country / { sub(/:$/, "", $2); print $2; exit }' /tmp/reg.before)
[ -z "$original_country" ] || iw reg set "$original_country"
cp -p /tmp/wireless.before /etc/config/wireless && wifi reload
```

## Compare MTK and OpenWrt

Keep the board's station calibration and the same RF routing for both runs.
The MTK source traces ATED writeback to the logical `Factory` partition.
The exact station command and the bytes it writes still need a same-unit
capture. On both builds, save the Factory calibration hash.

```sh
factory=$(awk '$4 == "\"Factory\"" { sub(/:$/, "", $1); print $1 }' /proc/mtd)
test -n "$factory" && dd if="/dev/$factory" bs=4096 count=160 of=/tmp/factory-e2p.bin &&
    test "$(wc -c < /tmp/factory-e2p.bin)" -eq 655360 && sha256sum /tmp/factory-e2p.bin
```

OpenWrt reads the first 4096 bytes at Factory offset 0. With debugfs mounted,
compare them on a calibrated OpenWrt unit, then repeat both checks after a
sysupgrade. An empty Factory uses the bring-up fallback.

```sh
dd if=/tmp/factory-e2p.bin of=/tmp/factory-header.bin bs=4096 count=1
cat /sys/kernel/debug/ieee80211/phy1/mt76/eeprom > /tmp/loaded-eeprom.bin &&
    cmp /tmp/factory-header.bin /tmp/loaded-eeprom.bin
```

On MTK, record `SkuTableIdx`, `SKUenable`, `BFBACKOFFenable` and `TxPower`
from the active radio profile. `TxPower` there is percent. For the 5 GHz
firmware reports.

```sh
iwpriv rax0 show Channel
iwpriv rax0 show HtBw
iwpriv rax0 set TxPowerInfo=0
iwpriv rax0 set TxPowerInfo=1
iwpriv rax0 set TxPowerInfo=2
dmesg | tail -n 150
```

Use `ra0` for 2.4 GHz. Match country, primary/center channel, width, MCS,
streams, active chains, beamforming and duty cycle using the lab's approved
traffic and measurement setup. Verify the transmitted mode with the analyzer.
Take at least three samples. Correct each port by adding its measured path
loss in dB to the instrument reading in dBm. Sum port powers in mW for an
aggregate result.
