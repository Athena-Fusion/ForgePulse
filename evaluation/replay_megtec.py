#!/usr/bin/env python3
"""Replay the Megtec machine recordings in Román-Ramírez et al. (2021), DOI 10.1016/j.dib.2021.107720."""

import argparse
import csv
import hashlib
import io
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "backend"))

from forgepulse_api.services.line_mapping import UNITS
from forgepulse_api.services.plant_csv import local_split_timestamp, mapped_reading
from forgepulse_api.services.sensor_analyzer import analyze_sensor_data


# The temperature probes in these files measure upper supply air specifically.
# The SLA fan and the lower supply probes identify other assets or locations.
CHANNELS = {
    "Line Speed Actual (M/Min)": ("line_speed_m_min", "m/min"),
    "Rewind Tension (N)": ("web_tension_n", "N"),
    "Zone 1 Upper Supply Temp (Deg. C)": ("dryer_zone_1_temp_c", "°C"),
    "Zone 2 Upper Supply Temp (Deg. C)": ("dryer_zone_2_temp_c", "°C"),
}
MACHINE_FILE = re.compile(r"Megtech and Mesys recordings/NEX_CAT\d+_\d+ coating Megtec file\.xlsx")


def source_rows(workbook):
    """Read the public workbooks' single OOXML worksheet, including its Excel row numbers."""
    with ZipFile(io.BytesIO(workbook)) as book:
        strings = ElementTree.fromstring(book.read("xl/sharedStrings.xml"))
        shared = ["".join(t.text or "" for t in si.findall(".//{*}t")) for si in strings]
        sheet = ElementTree.fromstring(book.read("xl/worksheets/sheet1.xml"))
    for row in sheet.findall(".//{*}sheetData/{*}row"):
        values = {}
        for cell in row.findall("{*}c"):
            value = cell.findtext("{*}v")
            if value is not None:
                col = cell.attrib["r"].rstrip("0123456789")
                values[col] = shared[int(value)] if cell.get("t") == "s" else value
        if values:
            yield int(row.attrib["r"]), values


def samples(archive, name):
    rows = source_rows(archive.read(name))
    _, header = next(rows)
    positions = {title: col for col, title in header.items()}
    required = {"Date", "Time", "Row Number", *CHANNELS}
    if len(positions) != len(header) or required - positions.keys():
        raise ValueError(f"{name} 的表头与数据说明不符")
    result = []
    for number, cells in rows:
        try:
            source_date = cells[positions["Date"]]
            source_clock = cells[positions["Time"]]
            local = local_split_timestamp(source_date, source_clock, "MDY")
            sample = {"source_file": name, "sheet_row": number, "source_row_id": cells[positions["Row Number"]],
                      "Date": source_date, "Time": source_clock, "local_time": local.isoformat()}
            for title, (field, unit) in CHANNELS.items():
                raw = cells.get(positions[title], "")
                sample[field] = None if not raw.strip() else mapped_reading(raw, UNITS[field][unit], name, number, title)
        except (KeyError, ValueError) as exc:
            raise ValueError(f"{name} 第 {number} 行：{exc}") from exc
        result.append(sample)
    return result


def observed_drifts(group):
    """Check only the four measured channels. The experiments supply no incident alarm limits."""
    fields = {field: None for field, _ in CHANNELS.values()}
    rows = [dict(sample, timestamp=sample["local_time"]) for sample in group]
    result = analyze_sensor_data(rows, fields)
    return [item for item in result["anomalies"] if item["type"].startswith("sustained_drift_")]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="论文随附的 mmc1.zip")
    parser.add_argument("--samples-csv", type=Path, help="将逐行实测值和来源写入一个新 CSV 文件")
    args = parser.parse_args()
    try:
        with args.archive.open("rb") as handle:
            checksum = hashlib.file_digest(handle, "sha256").hexdigest()
        print(f"原附件 SHA-256  {checksum}")
        all_samples = []
        drift_count = 0
        with ZipFile(args.archive) as bundle:
            names = sorted(n for n in bundle.namelist() if MACHINE_FILE.fullmatch(n))
            if len(names) != 12 or len(set(names)) != len(names):
                raise ValueError(f"原附件应含 12 份不同的 Megtec 记录，读取到 {len(names)} 份")
            for name in names:
                group = samples(bundle, name)
                if not group:
                    raise ValueError(f"{name} 没有采样行")
                times = [s["local_time"] for s in group]
                repeats = len(times) - len(set(times))
                reversed_rows = sum(b < a for a, b in zip(times, times[1:]))
                gaps = [(datetime.fromisoformat(b["local_time"]) - datetime.fromisoformat(a["local_time"]), a, b)
                        for a, b in zip(group, group[1:])]
                interval = ""
                if gaps:
                    gap, previous, following = max(gaps, key=lambda item: item[0])
                    interval = f"  最大相邻间隔 {gap.total_seconds():g} 秒（表内第 {previous['sheet_row']}、{following['sheet_row']} 行）"
                print(f"{name}  {len(group)} 行  {min(times)} 至 {max(times)}  重复 {repeats} 行  倒序 {reversed_rows} 处{interval}")
                for drift in observed_drifts(group):
                    endpoint = "peak" if drift["type"] == "sustained_drift_up" else "trough"
                    end_time = drift[f"{endpoint}_ts"]
                    change = drift[f"{endpoint}_value"] - drift["start_value"]
                    print(f"  连续漂移 {drift['field']}  {drift['start_ts']} 至 {end_time}  变化 {change:+g}")
                    drift_count += 1
                all_samples.extend(group)
        print(f"共 {len(all_samples)} 行。日期按月/日/年解析，时间保留记录当地钟面值。")
        for title, (field, unit) in CHANNELS.items():
            values = [s[field] for s in all_samples if s[field] is not None]
            span = f"{min(values):g} 至 {max(values):g} {unit}" if values else "无实测"
            print(f"{title}  →  {field}  {len(values)} 个读数  {span}")
        same_times = Counter(s["local_time"] for s in all_samples)
        print(f"跨全组重复的时刻数 {sum(count > 1 for count in same_times.values())}")
        print(f"持续漂移 {drift_count} 处（仅按测量序列核对连续性）")
        if args.samples_csv:
            with args.samples_csv.open("x", encoding="utf-8-sig", newline="") as out:
                writer = csv.DictWriter(out, fieldnames=tuple(all_samples[0]))
                writer.writeheader()
                writer.writerows(all_samples)
    except (OSError, BadZipFile, KeyError, ValueError, ElementTree.ParseError, StopIteration) as exc:
        parser.exit(1, f"Megtec 回放失败：{exc}\n")


if __name__ == "__main__":
    main()
