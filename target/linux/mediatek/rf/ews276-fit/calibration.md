# Wi-Fi calibration on OpenWrt 25.12

## Check the tools in Linux

```sh
ubus call system board
apk list --installed kmod-mt7915e
for tool in mt76-calibrate mt76-test iwpriv ated; do
    command -v "$tool" || echo "MISSING: $tool"
done
mt76-calibrate radios
```

Calibration saved to the logical NAND `Factory`
partition persists after reboot. RAM-boot settings and files in `/tmp`
are temporary.

## Calibrate and save

For a blank Factory, export the unit's two assigned Wi-Fi MAC
addresses in colon-separated form before saving. Replace the example
MACs. Recalibration keeps the stored MACs when both variables are unset.

```sh
export MT76_CAL_MAC_2G=02:11:22:33:44:50
export MT76_CAL_MAC_5G=02:11:22:33:44:51
```

The built-in board EEPROM is the initial radio seed. The station generates
per-unit group and DPD data. Confirm any instrument-driven trim in the
production station procedure as part of station qualification.

The station can set `MT76_CAL_BACKUP_DIR` to an existing mounted backup
directory for the unit. Otherwise the pre-write dump stays in
`/tmp/mt76-factory-calibration/factory-before.bin` until power-off. Retrieve that
file before rebooting or moving the unit off the station. For a repeat
save, use a fresh backup directory for the unit.

```sh
(
    set -e
    mt76-calibrate radios
    trap 'set +e; iwpriv ra0 set ATE=ATESTOP; iwpriv rax0 set ATE=ATESTOP; wifi up' EXIT
    wifi down
    iwpriv ra0 set ATE=ATESTART
    iwpriv ra0 set ATE=GROUPREK
    iwpriv ra0 set ATE=DPD2G
    iwpriv ra0 set ATE=ATESTOP
    iwpriv rax0 set ATE=ATESTART
    iwpriv rax0 set ATE=DPD5G
    iwpriv rax0 show stat
    iwpriv rax0 set ATE=ATESTOP
    dmesg > /tmp/factory-calibration-dmesg.txt
    if grep -E 'Retry message|Message .* timeout|Hardware restart was requested|Factory calibration failed' \
        /tmp/factory-calibration-dmesg.txt; then
        echo "Calibration aborted. Check the driver log before saving."
        exit 1
    fi
    ated -i ra0 -c 'sync eeprom all'
    mt76-calibrate apply
    trap - EXIT
    mt76-calibrate verify
)
```

ATESTART waits up to 15 seconds for the selected PHY’s wireless interfaces
to disappear after `wifi down`. Expect `group_prek complete`,
`dpd_2g complete`, and `dpd_5g complete`.
The save step writes the EEPROM and generated pre-calibration data, compares
the written NAND range byte for byte, and prints
`Factory calibration written and verified`. Apply rebinds the Wi-Fi driver
and brings Wi-Fi back up in the current session. PHY numbers can change
after the rebind. Verify prints
`Driver EEPROM matches Factory` and the hash of the full partition.
Record the hash. After reboot or sysupgrade, repeat:

```sh
mt76-calibrate verify
iw dev
dmesg | grep -E 'missing precal data|eeprom load fail|Message .* timeout|Hardware restart was requested'
```

Expect the same hash, both APs with their assigned MACs, and no matching
kernel errors. **If an MCU timeout or restart occurs during generation,
reboot before repeating all three calibration steps.**

For conducted diagnostics, find the AP name with `iw dev`, then run
`iw dev <ap-interface> station dump` after a client associates. Use an analyzer
for power and modulation checks. The [RF bench guide](README.md) shows
a finite TX frame test with `mt76-test`. Use the station-approved rates,
chain masks, channels and power for TX or RX tests. Stop the test with
`mt76-test <phy> set state=idle` before ending the session.

## MTK station compatibility

The commands above preserve the MediaTek shell spellings for ATE start,
group pre-calibration, both DPD bands, stop and `ated -c 'sync eeprom all'`.
`ra0` selects 2.4 GHz and `rax0` selects 5 GHz. Stations using the ATED
network daemon or HQA GUI need a shell-based station flow for this build.
The SDK `ated_ext` source reads the driver EEPROM and writes the named
`Factory` MTD partition at its configured offset. The exact production
station sequence and any additional trims still need a same-unit check.

The OpenWrt driver consumes the EEPROM at Factory offset `0`, flags at
`0x19a`, and the precal payload at `0x1010`. The writer preserves the
rest of the partition and uses logical MTD through NMBM. The source port
follows MediaTek's [MT7986 recalibration implementation](https://github.com/mediatek/softmac_mt76/blob/092420a2ebecb7ba4302544c36c119c586a61854/mt7915/testmode.c)
and [station CLI mappings](https://github.com/mediatek/mtk-openwrt-feeds/blob/932c2249b1a4f2a344e2c674c60e2ed41a15c1e2/feed/app/atenl/files/iwpriv.sh).
