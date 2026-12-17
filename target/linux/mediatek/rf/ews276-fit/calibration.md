# Openwrt-25.12 factory Wi-Fi calibration on MTK platforms

## Check the tools in Linux.

```sh
ubus call system board
for tool in mt76-calibrate mt76-test iwpriv ated; do
    command -v "$tool" || echo "MISSING: $tool"
done
mt76-calibrate radios
```

Calibration saved to the logical NAND `Factory`
partition persists after reboot. RAM-boot settings and files in `/tmp`
are temporary.

## Calibrate and save

For a blank Factory, export the unit's
assigned Wi-Fi MAC addresses before saving. Replace the example MACs.

```sh
export MT76_CAL_MAC_2G=02:11:22:33:44:50
export MT76_CAL_MAC_5G=02:11:22:33:44:51
```

The built-in board EEPROM is the initial radio seed. The station generates
per-unit group and DPD data. Confirm any instrument-driven trim in the
production station procedure before qualifying the flow.

The station can set `MT76_CAL_BACKUP_DIR` to an existing mounted backup
directory for the unit. Otherwise the pre-write dump stays in
`/tmp/mt76-factory-calibration/factory-before.bin` until power-off. Retrieve that
file before the unit leaves the station.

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
    ated -ira0 -c 'sync eeprom all'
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
and brings Wi-Fi back up in the current session. Verify prints
`Driver EEPROM matches Factory` and the hash of the full partition.
Record the hash and repeat the check after an upgrade. If `dmesg` shows an
MCU timeout or `Hardware restart was requested` during the session, skip the
save, restart the Wi-Fi driver and repeat all three calibration steps.

For conducted diagnostics, run `iw dev` for the active APs and
`iw dev phy1-ap0 station dump` after a client associates. Use an analyzer
for power and modulation checks. The `mt76-test` tool also
provides bounded TX frame and RX frame tests during a `start`/`stop`
session. Use the station-approved rates, chain masks, channels and power
for these tests. When using testmode directly, stop TX/RX with
`mt76-test phy0 set state=idle` before ending the session.

## MTK station compatibility

The commands above preserve the MediaTek shell spellings for ATE start,
group pre-calibration, both DPD bands, stop and `ated -c 'sync eeprom all'`.
`ra0` selects 2.4 GHz and `rax0` selects 5 GHz. If the station starts an
`ated` network daemon for an HQA GUI, use its shell interface for this
workflow. Verify the station procedure on the same unit, including any
instrument-driven power or frequency trim steps it performs.

The OpenWrt driver consumes the EEPROM at Factory offset `0`, flags at
`0x19a`, and the precal payload at `0x1010`. The writer preserves the
rest of the partition and uses logical MTD through NMBM. The source port
follows MediaTek's [MT7986 recalibration implementation](https://github.com/mediatek/softmac_mt76/blob/092420a2ebecb7ba4302544c36c119c586a61854/mt7915/testmode.c)
and [station CLI mappings](https://github.com/mediatek/mtk-openwrt-feeds/blob/932c2249b1a4f2a344e2c674c60e2ed41a15c1e2/feed/app/atenl/files/iwpriv.sh).

For another MT7986 dual-band product, select `mt76-factory-calibration` in
its factory build. Add `mediatek,factory-calibration` to that build's Wi-Fi
node and enable writes to its mapped EEPROM MTD partition. The tool finds
the radio and partition through sysfs and `mediatek,mtd-eeprom`. The
current layout requires a 2.4 GHz primary PHY, a 5 GHz secondary PHY and a
little-endian MT7986 EEPROM at offset zero on logical NAND. Qualify each
board's radio firmware, EEPROM layout and NAND mapping before factory use.
