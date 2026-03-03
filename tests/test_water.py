from contextlib import redirect_stderr
from datetime import date
from decimal import Decimal as D
import io
from pathlib import Path
import random
import tempfile
import unittest
from xml.etree import ElementTree as ET

from water import read_days, simulate, amount, graph, main

DAY = date(2026, 2, 1)


class TestWater(unittest.TestCase):
    def test_millimetre_rule(self):
        r = simulate([(DAY, 1, 0)], 80, 100)
        self.assertEqual(r["remaining"], 64)
        self.assertIsNone(r["coverage_pct"])

    def test_overflow_before_watering(self):
        r = simulate([(DAY, 10, 200)], 10, 50, 1, 20)
        self.assertEqual((r["supplied"], r["overflow"], r["deficit"]), (50, 70, 150))

    def test_starting_storage(self):
        r = simulate([(DAY, 0, 8), (DAY, 0, 3)], 15, 10, initial=10)
        self.assertEqual(r["short_days"], 1)
        self.assertEqual(r["deficit"], 1)

    def test_no_collection(self):
        r = simulate([(DAY, 10, 12)], 100, 10, 0)
        self.assertEqual(r["coverage_pct"], 0)
        self.assertEqual(r["collected"], 0)

    def test_invalid_inputs(self):
        for bad in ("NaN", "-1", "inf", "1e-7", "1e400", "abc"):
            with self.assertRaises(ValueError):
                amount(bad)
        for args in [(0, 1), (25, 0), (2, 5, 1.1), (2, 5, 1, 6)]:
            with self.assertRaises(ValueError):
                simulate([(DAY, 1, 10)], *args)

    def test_consecutive_dates(self):
        with tempfile.TemporaryDirectory() as folder:
            f = Path(folder) / "rain.csv"
            for day in ('2026-03-01', '2026-03-03'):
                f.write_text('date,rain_mm,demand_l\n2026-03-01,1,5\n' + day + ',0,0\n')
                with self.assertRaises(ValueError):
                    read_days(f)

    def test_demo(self):
        r = simulate(read_days('examples/garden.csv'), 80, 500)
        self.assertEqual((r["deficit"], r["supplied"], r["short_days"]), (373, 1652, 7))
        self.assertEqual(graph(r) + '\n', Path('examples/levels.svg').read_text(encoding='utf-8'))
        ET.fromstring(graph(r))

    def test_reject_overwrite(self):
        with redirect_stderr(io.StringIO()):
            self.assertEqual(main(["examples/garden.csv", "--roof", "30", "--tanks", "100",
                                   "--svg", "examples/garden.csv"]), 2)

    def test_conservation_and_monotonicity(self):
        rng = random.Random(14)
        days = [(DAY, D(rng.randrange(440))/10, rng.randrange(700)) for _ in range(500)]
        supplied = []
        for cap in (5, 20, 200, 600, 2000):
            r = simulate(days, 22, cap, "0.75", 3)
            self.assertEqual(3+r["collected"], r["remaining"]+r["supplied"]+r["overflow"])
            self.assertTrue(all(0 <= row["level"] <= cap for row in r["series"]))
            supplied.append(r["supplied"])
        self.assertEqual(supplied, sorted(supplied))
