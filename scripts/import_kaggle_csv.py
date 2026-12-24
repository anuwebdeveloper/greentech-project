"""Convert a Kaggle monthly climate CSV into data/climate_baselines.csv schema.

Expected input columns (customisable via flags):
    city, country, date (YYYY-MM-DD), avg_temp_c, [avg_humidity_pct], [avg_rainfall_mm]
"""

from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from datetime import datetime
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Aggregate Kaggle CSV into monthly city baselines.")
    parser.add_argument("--input", required=True, help="Path to source Kaggle CSV.")
    parser.add_argument("--output", default="data/climate_baselines.csv", help="Output CSV path.")
    parser.add_argument("--city-col", default="City")
    parser.add_argument("--country-col", default="Country")
    parser.add_argument("--date-col", default="dt")
    parser.add_argument("--temp-col", default="AverageTemperature")
    parser.add_argument("--humidity-col", default="")
    parser.add_argument("--rainfall-col", default="")
    parser.add_argument("--cities", default="Jaipur,Delhi,Mumbai,Bengaluru,Chennai,London,New York,Tokyo")
    args = parser.parse_args()

    allowed = {c.strip().lower() for c in args.cities.split(",") if c.strip()}
    buckets: dict[tuple[str, str, int], dict[str, list[float]]] = defaultdict(
        lambda: {"t": [], "h": [], "r": []}
    )

    with open(args.input, encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            city = (row.get(args.city_col) or "").strip()
            if not city or (allowed and city.lower() not in allowed):
                continue
            temp_raw = (row.get(args.temp_col) or "").strip()
            date_raw = (row.get(args.date_col) or "").strip()
            if not temp_raw or not date_raw:
                continue
            try:
                month = datetime.strptime(date_raw[:10], "%Y-%m-%d").month
                temp = float(temp_raw)
            except ValueError:
                continue
            country = (row.get(args.country_col) or "").strip()
            key = (city, country, month)
            buckets[key]["t"].append(temp)
            if args.humidity_col and row.get(args.humidity_col):
                buckets[key]["h"].append(float(row[args.humidity_col]))
            if args.rainfall_col and row.get(args.rainfall_col):
                buckets[key]["r"].append(float(row[args.rainfall_col]))

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["city", "country", "month", "avg_temp_c", "avg_humidity_pct", "avg_rainfall_mm", "source_tag"])
        for (city, country, month) in sorted(buckets.keys()):
            b = buckets[(city, country, month)]
            avg_t = round(sum(b["t"]) / len(b["t"]), 2)
            avg_h = round(sum(b["h"]) / len(b["h"]), 1) if b["h"] else 60.0
            avg_r = round(sum(b["r"]) / len(b["r"]), 1) if b["r"] else 0.0
            writer.writerow([city, country, month, avg_t, avg_h, avg_r, "kaggle_imported"])

    print(f"Wrote {len(buckets)} monthly baseline rows to {out_path}")


if __name__ == "__main__":
    main()
