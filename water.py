"""Daily rainwater balance in litres, with inflow before demand."""
from __future__ import annotations
import argparse
import csv
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, getcontext
import json
from pathlib import Path
import sys

getcontext().prec = 40
D = Decimal


def amount(raw, limit="1000000"):
    try:
        value = D(str(raw))
    except (ValueError, InvalidOperation):
        raise ValueError(f"Некорректное число {raw!r}") from None
    if (not value.is_finite() or value < 0 or value > D(limit)
            or abs(value.as_tuple().exponent) > 6):
        raise ValueError(f"Ожидается число от 0 до {limit}, до 6 дробных знаков")
    return value


def read_days(path):
    rows = []
    with Path(path).open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source, strict=True)
        if reader.fieldnames != ["date", "rain_mm", "demand_l"]:
            raise ValueError("Нужны столбцы date,rain_mm,demand_l")
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"Строка {reader.line_num}: нужны три значения")
            today = date.fromisoformat(row["date"])
            if rows and today != rows[-1][0] + timedelta(days=1):
                raise ValueError(f"Проверьте дату {today}: нужен непрерывный ряд")
            rows.append((today, amount(row["rain_mm"], "3000"), amount(row["demand_l"])))
    if not 1 <= len(rows) <= 3660:
        raise ValueError("Нужны данные за 1–3660 дней")
    return rows


def simulate(days, roof, capacity, coefficient="0.8", initial="0"):
    roof, capacity = amount(roof), amount(capacity)
    coefficient, initial = amount(coefficient, "1"), amount(initial)
    if initial > capacity or not roof or not capacity or not days:
        raise ValueError("Проверьте площадь, вместимость, исходный запас и данные")
    level = initial
    series = []
    for day, rain, demand in days:
        rain, demand = amount(rain, "3000"), amount(demand)
        inflow = rain * roof * coefficient
        spill = max(D(0), level + inflow - capacity)
        available = level + inflow - spill
        supplied = min(demand, available)
        level = available - supplied
        series.append(dict(date=day.isoformat(), collected=inflow, supplied=supplied,
                           deficit=demand-supplied, overflow=spill, level=level))
    totals = {key: sum(row[key] for row in series)
              for key in ("collected", "supplied", "deficit", "overflow")}
    required = totals["supplied"] + totals["deficit"]
    coverage = totals["supplied"] * 100 / required if required else None
    assert initial + totals["collected"] == totals["supplied"] + totals["overflow"] + level
    return dict(capacity=capacity, initial=initial, remaining=level, **totals,
                coverage_pct=coverage, short_days=sum(row["deficit"] > 0 for row in series),
                series=series)


def graph(result):
    """A single tank trace with shortage markers, independent of the comparison."""
    seq = result["series"]
    cap = result["capacity"]
    def point(index, level):
        return f"{70+865*index/len(seq):.1f},{310-182*level/cap:.1f}"
    coordinates = [point(0, result["initial"])]
    marks = []
    for i, row in enumerate(seq, 1):
        coordinates.append(point(i, row["level"]))
        if row["deficit"]:
            x, y = coordinates[-1].split(",")
            marks.append(f'<circle cx="{x}" cy="{y}" r="4.5" fill="#ff9467"/>')
    poly = " ".join(coordinates)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 396" width="1000" height="396">
<title>Остаток воды в баке по дням</title>
<rect width="1000" height="396" rx="19" fill="#0f323f"/>
<g fill="#effcff" font-family="sans-serif" font-size="18">
<text x="58" y="60" font-size="30" font-weight="bold">Запас воды · {cap:f} л</text>
<circle cx="660" cy="53" r="6" fill="#ff9467"/>
<text x="678" y="60">Дни с дефицитом · {len(marks)}</text>
<path d="M70 128H935M70 219H935M70 310H935" stroke="#427079"/>
<text x="70" y="113">Полный бак</text>
<polygon fill="#2b857e" fill-opacity=".58" points="70,310 {poly} 935,310"/>
<polyline fill="none" stroke="#8cf2d5" stroke-width="3" stroke-linejoin="round" points="{poly}"/>
{''.join(marks)}
<text x="70" y="353">Старт · {seq[0]['date']}</text>
<text x="935" y="353" text-anchor="end">{seq[-1]['date']} · {result['remaining']:.1f} л</text>
</g></svg>'''


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("file", type=Path)
    ap.add_argument("--roof", required=True, help="Горизонтальная проекция кровли в м²")
    ap.add_argument("--tanks", required=True, help="Вместимости баков через запятую, л")
    ap.add_argument("--coefficient", default="0.8")
    ap.add_argument("--initial", default="0")
    ap.add_argument("--json", type=Path)
    ap.add_argument("--svg", type=Path, help="График для первого бака")
    args = ap.parse_args(argv)
    try:
        paths = [p.resolve() for p in (args.file, args.svg, args.json) if p]
        if len(set(paths)) != len(paths):
            raise ValueError("Укажите разные пути для входа и отчётов")
        days = read_days(args.file)
        tanks = [amount(v) for v in args.tanks.split(",")]
        if not 1 <= len(tanks) <= 16 or len(set(tanks)) != len(tanks):
            raise ValueError("Укажите от 1 до 16 разных баков")
        reports = [simulate(days, args.roof, t, args.coefficient, args.initial) for t in tanks]
        if args.svg:
            args.svg.write_text(graph(reports[0]) + "\n", encoding="utf-8")
        if args.json:
            args.json.write_text(json.dumps(reports, default=str, indent=2) + "\n", encoding="utf-8")
        print("Бак, л | Из бака, л | Дефицит, л | Перелив, л | Покрытие | Дней дефицита")
        for r in reports:
            coverage = "—" if r["coverage_pct"] is None else f'{r["coverage_pct"]:.1f}%'
            print(f'{r["capacity"]:6g} | {r["supplied"]:10.1f} | {r["deficit"]:10.1f} | '
                  f'{r["overflow"]:10.1f} | {coverage:>8} | {r["short_days"]:>3}')
        return 0
    except (ValueError, OSError, OverflowError, csv.Error) as exc:
        print(f"water-budget: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
