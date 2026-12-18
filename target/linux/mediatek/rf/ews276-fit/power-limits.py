#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Convert EWS276-FIT spreadsheet power limits into mt76 DT properties."""

import argparse
import csv
import hashlib
import re
from decimal import Decimal
from pathlib import Path

DATA = Path(__file__).resolve().parent
MARKETS = {"US": "FCC", "CA": "IC", "CE": "CE"}
FCC_CHANNELS = {"2g": range(1, 12), "5g": (36, 40, 44, 48, 149, 153, 157, 161, 165)}
CE_CHANNELS = {"2g": range(1, 14), "5g": (36, 40, 44, 48)}
CHANNELS = {"US": FCC_CHANNELS, "CA": FCC_CHANNELS, "CE": CE_CHANNELS}
# Union of the market-specific bench channels. mt7915 applies each profile's
# channel restrictions again on regulatory updates.
FREQUENCY_RANGES = ((2402000, 2482000), (5170000, 5250000), (5735000, 5835000))
BANDS = {"2.4G": "2g", "5G": "5g", "6G": "6g"}
WIDTHS = ("bw20", "bw40", "bw80", "bw160")
SMALL_RUS = ("ru26", "ru52", "ru106")
RUS = SMALL_RUS + ("ru242", "ru484", "ru996", "ru2x996")
CHAINS = (1, 2, 3, 4, 2, 3, 4, 3, 4, 4)
COMBINATIONS = ("1t1ss", "2t1ss", "3t1ss", "4t1ss", "2t2ss", "3t2ss",
                "4t2ss", "3t3ss", "4t3ss", "4t4ss")
LEGACY_RATES = {"cck": ("1", "2", "5p5", "11"),
                "ofdm": ("6", "9", "12", "18", "24", "36", "48", "54")}
RATE_GROUPS = {**LEGACY_RATES, **{part: tuple(f"m{i}" for i in range(12))
                               for part in WIDTHS + RUS}}
RATE_GROUPS["bw40"] += ("ht_mcs32",)
PATH_GROUPS = {"cck": COMBINATIONS[:4], "ofdm": COMBINATIONS[:4],
               "ofdm_bf": COMBINATIONS[1:4]}
for group in WIDTHS + SMALL_RUS:
    PATH_GROUPS[group] = COMBINATIONS
    PATH_GROUPS[group + "_bf"] = COMBINATIONS if group in SMALL_RUS else COMBINATIONS[1:]
SCHEMAS = {"rates": RATE_GROUPS, "paths": PATH_GROUPS}

MTK_RATE_LABELS = (
    "CCK_1M", "CCK_2M", "CCK_5.5M", "CCK_11M",
    "OFDM_6M", "OFDM_9M", "OFDM_12M", "OFDM_18M",
    "OFDM_24M", "OFDM36M", "OFDM_48M", "OFDM_54M",
    *("HT40_MCS32" if label == "ht_mcs32" else label.upper()
      for group in WIDTHS + RUS for label in RATE_GROUPS[group]),
)

# Half-dBm aggregate bench ceilings. The US exposure report's tune-up limits
# and grant maxima both apply. CA uses the same provisional bench envelope.
# Chain subtraction rounds 10*log10(N) UP to the next half dB.
FCC_CEILINGS = {"2g": (47, 34), "low": (52, 41), "high": (56, 43)}
# CE bench ceilings start from 20/23 dBm EIRP and the board's 5 dBi
# nominal antennas. Reserve another 6.5 dB for coherent four-chain BF.
CEILINGS = {"US": FCC_CEILINGS, "CA": FCC_CEILINGS,
            "CE": {"2g": (30, 17), "low": (36, 23)}}
CHAIN_CEIL = (0, 0, 7, 10, 13)


def columns(schema):
    return [f"{group}_{label}_dbm" for group, labels in schema.items() for label in labels]


def half_dbm(value):
    if not re.fullmatch(r"\d{1,2}(?:\.[05]0*)?", value):
        raise ValueError(f"expected nonnegative dBm in 0.5 steps, got {value!r}")
    val = int(Decimal(value) * 2)
    if val > 63:
        raise ValueError(f"dBm out of range: {value}")
    return val


def mtk_headers(kind):
    if kind == "rates":
        return (MTK_RATE_LABELS,)

    def path_labels(groups):
        return tuple(label.upper() for labels in groups.values() for label in labels)

    # The MT7986 parser consumes 147 positional values. The vendor export
    # labels 1T1ss at the start of BW80/BW160 BF, giving 149 labels for 147
    # values. Validate the known header and follow the parser's order.
    exported = {**PATH_GROUPS, "bw80_bf": COMBINATIONS, "bw160_bf": COMBINATIONS}
    return (path_labels(PATH_GROUPS), path_labels(exported))


def read_mtk(path, kind, schema):
    headers = mtk_headers(kind)
    count = len(columns(schema))
    with path.open(encoding="utf-8-sig", newline="") as source:
        band = None
        result = {}
        for row in csv.reader(source):
            if not row:
                continue
            label = row[0].strip()
            if label.startswith("Band:"):
                band = BANDS[label.split(":", 1)[1].strip()]
                fields = [value.strip().upper() for value in row[1:]]
                while fields and not fields[-1]:
                    fields.pop()
                fields = tuple(fields)
                if fields not in headers:
                    raise ValueError(f"{path}: unexpected MT7986 column order at {label}")
            elif label.startswith("Ch"):
                if band is None or not re.fullmatch(r"Ch\d+", label):
                    raise ValueError(f"{path}: unexpected row {label}")
                key = (band, int(label[2:]))
                if key in result or len(row) < count + 1 or any(row[count + 1:]):
                    raise ValueError(f"{path}: duplicate or wrong number of values at {key}")
                values = [value.strip() for value in row[1:count + 1]]
                for value in values:
                    half_dbm(value)
                result[key] = values
    return result


def import_mtk(source_dir, output_dir):
    imports = []
    for country, region in MARKETS.items():
        keys = [(band, ch) for band, channels in CHANNELS[country].items() for ch in channels]
        for kind, schema in SCHEMAS.items():
            name = "mt7986-sku" + ("-bf" if kind == "paths" else "")
            src = source_dir / f"{name}.{region}.dat"
            rows = read_mtk(src, kind, schema)
            if any(key not in rows for key in keys):
                raise ValueError(f"{src}: missing an enabled channel")
            target = output_dir / f"{country}-{kind}.csv"
            if target.exists():
                raise FileExistsError(target)
            imports.append((src, target, schema, rows, keys))

    output_dir.mkdir(parents=True, exist_ok=True)
    for src, target, schema, rows, keys in imports:
        with target.open("x", encoding="utf-8", newline="") as out:
            writer = csv.writer(out, lineterminator="\n")
            writer.writerow(["band", "channel"] + columns(schema))
            writer.writerows([*key, *rows[key]] for key in keys)
        digest = hashlib.sha256(src.read_bytes()).hexdigest()
        print(f"{target.name} <- {src.name} sha256={digest}")


def read_csv(path, schema, channels):
    result = {}
    with path.open(encoding="utf-8-sig", newline="") as file:
        records = csv.reader(file)
        header = ["band", "channel"] + columns(schema)
        if next(records, None) != header:
            raise ValueError(f"{path}: column names or order changed")
        for line, row in enumerate(records, 2):
            if len(row) != len(header):
                raise ValueError(f"{path}:{line}: wrong number of columns")
            band, ch = row[:2]
            key = (band, int(ch))
            if key in result or key[1] not in channels.get(band, ()):
                raise ValueError(f"{path}:{line}: duplicate or unreviewed channel {key}")
            try:
                values = iter(half_dbm(value.strip()) for value in row[2:])
                result[key] = {group: [next(values) for _ in labels]
                               for group, labels in schema.items()}
            except ValueError as error:
                raise ValueError(f"{path}:{line}: {error}") from error
    for band, band_channels in channels.items():
        for ch in band_channels:
            if (band, ch) not in result:
                raise ValueError(f"{path}: missing {band} channel {ch}")
    return result


def row_for_channel(tables, channels, group, band, ch):
    # Vendor uses center channel in 2.4 GHz. MT76 has one row per primary.
    # Use the least value of that row and both possible HT40 centers.
    candidates = [ch]
    if band == "2g":
        candidates.extend((ch + other) // 2 for other in (ch - 4, ch + 4)
                          if other in channels[band])
    return [min(values) for values in zip(*(tables[band, c][group] for c in candidates))]


def limits(rates, paths, market, band, channel):
    channels = CHANNELS[market]
    normal, bf = CEILINGS[market][band if band == "2g" else "low" if channel < 100 else "high"]

    def rate(group):
        return [min(value, normal - CHAIN_CEIL[4])
                for value in row_for_channel(rates, channels, group, band, channel)]

    def path(group, chains, beamforming=False):
        values = row_for_channel(paths, channels, group, band, channel)
        ceiling = bf if beamforming else normal
        return [min(value, ceiling - CHAIN_CEIL[n]) for value, n in zip(values, chains)]

    mcs = [rate(width)[:10] for width in WIDTHS]
    # The same byte is sent as HT40 MCS32 and VHT40 MCS8.
    mcs[1][8] = min(mcs[1][8], rate("bw40")[12])
    wide_bf = [[127] + path(width + "_bf", CHAINS[1:], True) for width in WIDTHS]
    return {
        "rates-cck": [rate("cck")],
        "rates-ofdm": [rate("ofdm")],
        "rates-mcs": [[1] + row for row in mcs],
        "rates-ru": [[1] + rate(ru) for ru in RUS],
        "paths-cck": [path("cck", CHAINS[:4])],
        "paths-ofdm": [path("ofdm", CHAINS[:4])],
        "paths-ofdm-bf": [[127] + path("ofdm_bf", CHAINS[1:4], True)],
        "paths-ru": [[1] + path(group, CHAINS) for group in SMALL_RUS + WIDTHS],
        "paths-ru-bf": ([[1] + path(ru + "_bf", CHAINS, True) for ru in SMALL_RUS]
                        + [[1] + row for row in wide_bf]),
    }


def load_limits(data_dir):
    tables = {}
    for market, channels in CHANNELS.items():
        rates, paths = (read_csv(data_dir / f"{market}-{kind}.csv", schema, channels)
                        for kind, schema in SCHEMAS.items())
        tables[market] = {(band, ch): limits(rates, paths, market, band, ch)
                          for band, band_channels in channels.items() for ch in band_channels}
    # At probe and for other regulatory regions, use the common channels and
    # lowest limits across all three bench profiles.
    common = set.intersection(*(set(records) for records in tables.values()))
    fallback = {}
    for key in sorted(common):
        fallback[key] = {}
        for prop in tables["US"][key]:
            entries = [records[key][prop] for records in tables.values()]
            fallback[key][prop] = [[min(values) for values in zip(*rows)]
                                   for rows in zip(*entries)]
    tables["fallback"] = fallback

    return tables


def generate(data_dir):
    tables = load_limits(data_dir)
    ranges = ", ".join(f"<{start} {end}>" for start, end in FREQUENCY_RANGES)
    lines = ["// SPDX-License-Identifier: (GPL-2.0 OR MIT)",
             "// Generated by power-limits.py. Edit the RF CSVs.",
             "", "&wifi {", f"\tieee80211-freq-limit = {ranges};",
             "\tpower-limits {"]
    for country, records in tables.items():
        lines.append(f"\t\tprofile-{country.lower()} {{")
        if country == "CE":
            lines.append('\t\t\tregdomain = "etsi";')
        elif country in MARKETS:
            lines.append(f'\t\t\tcountry = "{country}";')
        for band in FCC_CHANNELS:
            channels = [ch for record_band, ch in records if record_band == band]
            lines.append(f"\t\t\ttxpower-{band} {{")
            blocked = {prop: [[1] * len(row) for row in rows]
                       for prop, rows in records[band, channels[0]].items()}
            # The initial power scan runs before the OF frequency filter.
            # Missing entries in that scan disable the firmware path table.
            for ch in (*channels, "blocked"):
                lines.extend([f"\t\t\t\tchannel-{ch} {{",
                              "\t\t\t\t\tchannels = " +
                              ("<1 255>;" if ch == "blocked" else f"<{ch} {ch}>;")])
                if ch == "blocked":
                    lines.append("\t\t\t\t\templus,channel-disabled;")
                for prop, rows in (blocked if ch == "blocked" else records[band, ch]).items():
                    encoded = ",\n\t\t\t\t\t\t".join(
                        "/bits/ 8 <" + " ".join(str(value & 255) for value in row) + ">"
                        for row in rows)
                    lines.append(f"\t\t\t\t\t{prop} = {encoded};")
                lines.append("\t\t\t\t};")
            lines.append("\t\t\t};")
        lines.append("\t\t};")
    return "\n".join(lines + ["\t};", "};", ""])


def readback_limits(properties):
    rates = {"OFDM (TMAC)": properties["rates-ofdm"][0]}
    paths = {"OFDM": properties["paths-ofdm"][0],
             "BF-OFDM": properties["paths-ofdm-bf"][0]}
    mcs = [row[1:] for row in properties["rates-mcs"]]
    rates["CCK (TMAC)"] = properties["rates-cck"][0]
    rates["HT_BW20 (TMAC)"] = mcs[0][:8]
    rates["HT_BW40 (TMAC)"] = mcs[1][:9]
    paths["CCK"] = properties["paths-cck"][0]
    for i, width in enumerate((20, 40, 80, 160)):
        rates[f"VHT_BW{width} (TMAC)"] = mcs[i] + [0, 0]
    for ru, row in zip(RUS, properties["rates-ru"]):
        suffix = "RU2x996" if ru == "ru2x996" else ru.upper()
        rates[f"HE_{suffix} (TMAC)"] = row[1:]
    path_names = ("RU26", "RU52", "RU106", "BW20/RU242", "BW40/RU484",
                  "BW80/RU996", "BW160/RU2x996")
    for name, normal, bf in zip(path_names, properties["paths-ru"], properties["paths-ru-bf"]):
        paths[name] = normal[1:]
        paths[f"BF-{name}"] = bf[1:]
    for i, width in enumerate((20, 40), 3):
        paths[f"HT/VHT{width}"] = properties["paths-ru"][i][1:]
        paths[f"BF-HT/VHT{width}"] = properties["paths-ru-bf"][i][1:]
    return rates, paths


def verify_readback(file, expected, skip, padding):
    rows = {}
    for line in file.read_text(encoding="utf-8").splitlines():
        label, _, values = line.partition(":")
        label = label.strip()
        if label in expected:
            if label in rows:
                raise ValueError(f"{file}: duplicate {label}")
            rows[label] = [int(value) for value in values.split()]
    checked = 0
    for label, ceilings in expected.items():
        if label in skip:
            continue
        values = rows.get(label, [])
        if len(values) != len(ceilings):
            raise ValueError(f"{file}: missing or incomplete {label}")
        for index, (value, ceiling) in enumerate(zip(values, ceilings)):
            if ceiling == 127:
                continue
            if index in padding.get(label, ()):
                if value != 0:
                    raise ValueError(f"{file}: expected zero padding in {label}")
                continue
            if value > ceiling:
                raise ValueError(f"{file}: {label} cell {index + 1} reports "
                                 f"{value/2:g} dBm, above {ceiling/2:g} dBm")
            checked += 1
    return checked


def verify_firmware(data_dir, country, band, channel, rate_file, path_file):
    properties = load_limits(data_dir)[country][band, channel]
    rates, paths = readback_limits(properties)
    channel_header = re.search(r"Tx power table \(channel (\d+)\)",
                               rate_file.read_text(encoding="utf-8"))
    if not channel_header or int(channel_header.group(1)) != channel:
        raise ValueError(f"{rate_file}: expected channel {channel}")
    skip_rates = {"CCK (TMAC)"} if band == "5g" else set()
    skip_paths = {"CCK"} if band == "5g" else set()
    vht_padding = {name: (10, 11) for name in rates if name.startswith("VHT_")}
    rate_count = verify_readback(rate_file, rates, skip_rates, vht_padding)
    path_count = verify_readback(path_file, paths, skip_paths, {})
    print(f"{country} {band} channel {channel}: {rate_count} rate and "
          f"{path_count} path cells within DTB ceilings")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DATA)
    parser.add_argument("--output", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--import-mtk", type=Path, metavar="SOURCE_DIR")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--verify-readback", nargs=5,
                      metavar=("MARKET", "BAND", "CHANNEL", "RATE_FILE", "PATH_FILE"))
    args = parser.parse_args()
    try:
        if args.import_mtk:
            import_mtk(args.import_mtk, args.data_dir)
            return
        if args.verify_readback:
            country, band, channel, rates, paths = args.verify_readback
            verify_firmware(args.data_dir, country, band, int(channel), Path(rates), Path(paths))
            return
        if args.output is None:
            parser.error("--output is required unless importing")
        result = generate(args.data_dir)
        if args.check:
            if args.output.read_text(encoding="utf-8") != result:
                raise ValueError(f"{args.output} is stale. Regenerate it from the RF CSVs")
            print("EWS276-FIT RF CSV and DTS match")
        else:
            args.output.write_text(result, encoding="utf-8")
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
