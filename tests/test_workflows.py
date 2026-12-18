"""Integration checks for instrument data, paper windows and transfer to a new pixel job."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import pandas as pd

from fy4b_lst.catalog import run_region
from fy4b_lst.jobs import read_config
from fy4b_lst.paper import BASE, ROOT, paper_cases
from fy4b_lst.pipeline import STEP, read_inputs
from fy4b_lst.radiance import check_parameters
from fy4b_lst.raw import DEFAULT_COEF, load_observations

EX = ROOT / "examples/advanced"


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.options = SimpleNamespace(
            start=None, end=None, bbox=None, action="run", models=None, no_plots=True
        )

    @unittest.skipUnless(
        DEFAULT_COEF.is_file() and any((ROOT / "parameters/agri").glob("FY4B_AGRI_SRF*")),
        "Requires local NSMC and RTTOV parameters",
    )
    def test_responses(self):
        self.assertTrue(DEFAULT_COEF.is_file())
        check_parameters(ROOT / "parameters")

    @unittest.skipUnless(
        all(
            (BASE / c[field]).is_file()
            for c in paper_cases().values()
            for field in ("inputs", "startup_file")
            if field in c
        ),
        "Requires the local prepared paper tables",
    )
    def test_archived_acquisitions(self):
        frames = pd.read_csv(BASE / "acquisitions.csv.gz", dtype={"frame_key": str})
        cases = paper_cases()
        self.assertEqual(len(cases), 6)
        for name, c in cases.items():
            table = read_inputs(BASE / c["inputs"])
            self.assertEqual(len(table), 1440)
            self.assertEqual(table.slot_utc.iloc[0], pd.Timestamp(c["start_utc"]))
            self.assertTrue(table.slot_utc.diff().iloc[1:].eq(STEP).all())
            self.assertTrue((BASE / c["parameters"]).is_file())
            if "startup_file" in c:
                warmup = read_inputs(BASE / c["startup_file"])
                self.assertTrue((warmup.slot_utc < table.slot_utc.iloc[0]).all())
                table = pd.concat([warmup, table])
            self.assertEqual(
                frames[frames.case == name].frame_key.tolist(), table.frame_key.dropna().tolist()
            )

    @unittest.skipUnless(
        (ROOT / "outputs/paper_raw/gyirong_2026/inputs.csv.gz").is_file(), "Needs the Gyirong raw run"
    )
    def test_raw_schedule(self):
        c = paper_cases()["gyirong_2026"].copy()
        c.update(
            observations=str(ROOT / "outputs/paper_raw/gyirong_2026/inputs.csv.gz"),
            case="gyirong_2026",
            frame_policy="paper",
            acquisitions="acquisitions.csv.gz",
        )
        geo = pd.read_csv(BASE / c["geometry"])
        start = pd.Timestamp(c["start_utc"])
        end = start + STEP * 4
        obs = load_observations(c, BASE, geo, start, end, self.dir)
        self.assertGreater(len(obs), 1)
        self.assertNotIn("c13_down", obs)
        path = self.dir / "missing.csv"
        obs.iloc[1:].to_csv(path, index=False)
        c["observations"] = str(path)
        with self.assertRaisesRegex(ValueError, "Missing paper acquisitions"):
            load_observations(c, BASE, geo, start, end, self.dir)
        self.assertEqual(pd.read_csv(self.dir / "frame_differences.csv").status.tolist(), ["missing"])

    @unittest.skipUnless(
        (ROOT / "parameters/agri/agri_c13_c14_luts.npz").is_file()
        and all(
            (ROOT / f"outputs/paper_raw/gyirong_{y}/inputs.csv.gz").is_file() for y in [2024, 2025, 2026]
        ),
        "Requires local Gyirong inputs and NSMC LUTs",
    )
    def test_region_train_and_reuse(self):
        conf = read_config(EX / "region_prepared.json")
        conf["end"] = "2026-08-11T03:00"
        dest = self.dir / "fit"
        self.options.action = "fit"
        run_region(conf, EX, dest, self.options)
        key = "FY4B_R0646_C0919"
        self.assertFalse((dest / key / "curve.csv").exists())
        self.options.action = "run"
        run_region(conf, EX, self.dir / "auto", self.options)
        self.options.models = dest
        run_region(conf, EX, self.dir / "again", self.options)
        a = pd.read_csv(self.dir / "auto" / key / "curve.csv")
        self.assertEqual(len(a), 12)
        pd.testing.assert_frame_equal(a, pd.read_csv(self.dir / "again" / key / "curve.csv"))
        self.assertEqual(pd.Timestamp(a.slot_utc.iloc[0]), pd.Timestamp("2026-08-10T18:15Z"))
        self.options.start = "2025-08-12"
        with self.assertRaisesRegex(ValueError, "Calibration includes target"):
            run_region(conf, EX, self.dir / "bad", self.options)

    @unittest.skipUnless(
        (ROOT / "parameters/agri/agri_c13_c14_luts.npz").is_file()
        and all((ROOT / f"outputs/paper_raw/gyirong_{y}/inputs.csv.gz").is_file() for y in [2026]),
        "Requires local Gyirong inputs and NSMC LUTs",
    )
    def test_prefix(self):
        conf = read_config(EX / "region_prepared.json")
        conf.update(
            start="2026-08-18", end="2026-08-19", calibration={"mode": "prefix", "start": "2026-08-11"}
        )
        run_region(conf, EX, self.dir, self.options)
        root = self.dir / "FY4B_R0646_C0919"
        d = pd.read_csv(root / "curve.csv")
        c = read_config(root / "parameters.json")["calibration"]
        self.assertLess(pd.Timestamp(c["last_sample_utc"]), pd.Timestamp(d.slot_utc.iloc[0]))
        self.assertEqual(len(d), 96)
        conf["calibration"]["end"] = "2026-08-19"
        with self.assertRaisesRegex(ValueError, "Training must precede"):
            run_region(conf, EX, self.dir, self.options)
