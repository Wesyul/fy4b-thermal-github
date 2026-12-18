"""Integration tests run when local inputs have been prepared."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

from fy4b_lst.jobs import configure, read_config, select_jobs, window
from fy4b_lst.pipeline import FIELDS, Estimator, read_inputs
from fy4b_lst.stream import PixelStream

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "examples/advanced"


def needs_inputs(*names):
    paths = [ROOT / "parameters/agri/agri_c13_c14_luts.npz"]
    paths.extend(ROOT / "outputs/paper_raw" / key / "inputs.csv.gz" for key in names)
    return unittest.skipUnless(
        all(x.is_file() for x in paths), "Run the requested windows in examples/paper_raw.json first"
    )


class EngineTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name)

    @needs_inputs("gorkha_2026")
    def test_training_split(self):
        cfg = read_config(BASE / "prefix.json")
        c = configure(cfg, BASE, self.out)
        model = read_config(c["parameters"])
        start, end = window(c)
        self.assertLess(pd.Timestamp(model["calibration"]["last_sample_utc"]), start)
        d = read_inputs(BASE / cfg["inputs"])
        d.loc[d.slot_utc >= start, "c13_toa_bt_k"] = 210
        d.to_csv(self.out / "perturbed.csv", index=False)
        cfg["inputs"] = str(self.out / "perturbed.csv")
        test = configure(cfg, BASE, self.out / "trial")
        new = read_config(test["parameters"])
        for k in ("dynamics", "spectrum"):
            self.assertEqual(new[k], model[k])
        self.assertEqual(model["background"]["coefficients"], new["background"]["coefficients"])
        cfg["training"]["end_utc"] = end.isoformat()
        with self.assertRaisesRegex(ValueError, "Calibration must end"):
            configure(cfg, BASE, self.out)

    @needs_inputs("gorkha_2026")
    def test_sparse_training(self):
        c = read_config(BASE / "prefix.json")
        c["training"]["start_utc"] = (window(c)[0] - pd.Timedelta(minutes=30)).isoformat()
        with self.assertRaisesRegex(ValueError, "30 strict-clear|No valid strict-clear"):
            configure(c, BASE, self.out)

    @needs_inputs("gyirong_2024", "gyirong_2025", "gyirong_2026")
    def test_stream_resume(self):
        path = BASE / "history.json"
        cfg = configure(read_config(path), BASE, self.out)
        d = read_inputs(BASE / cfg["inputs"])
        d = d[d.slot_utc >= window(cfg)[0]].iloc[20:50]
        cfg.update(start_utc=d.slot_utc.iloc[0].isoformat(), slots=len(d))
        batch, _ = Estimator(cfg, BASE).run(d)
        checkpoint = None
        records = []
        for i, row in enumerate(d.to_dict("records")):
            if i in (0, 13):
                worker = PixelStream(path, cfg["parameters"])
            result, checkpoint = worker.advance(row, checkpoint)
            records.append(json.loads(json.dumps(result, allow_nan=False)))
        live = pd.DataFrame(records)
        np.testing.assert_allclose(live[FIELDS], batch[FIELDS], atol=1e-10, rtol=0)
        np.testing.assert_array_equal(live.updated, batch.updated)
        np.testing.assert_array_equal(live.daylight, batch.daylight)
        self.assertTrue(live.updated.any() and not live.updated.all())
        with self.assertRaises(ValueError):
            worker.advance(row, checkpoint)
        with self.assertRaises(ValueError):
            worker.advance(dict(row, pixel_id="other"))
        with self.assertRaises(ValueError):
            PixelStream(BASE / "prefix.json", cfg["parameters"])

    def test_region_time_selection(self):
        jobs = select_jobs(
            read_config(BASE / "region.json"),
            BASE,
            [85, 28, 86, 29],
            "2026-08-18T00:00:00+05:45",
            "2026-08-19T00:00:00+05:45",
        )
        self.assertEqual(list(jobs), ["gyirong"])
        self.assertEqual(jobs["gyirong"]["slots"], 96)
        with self.assertRaises(ValueError):
            select_jobs(read_config(BASE / "region.json"), BASE, [0, 0, 1, 1])

    @needs_inputs("gorkha_2026")
    def test_emissivity_is_separate(self):
        c = read_config(ROOT / "data/paper/cases.json")["gorkha_2026"]
        a = Estimator(c, ROOT / "data/paper")
        b = Estimator(dict(c, emissivity=dict(c["emissivity"], value=1)), ROOT / "data/paper")
        row = read_inputs(ROOT / "outputs/paper_raw/gorkha_2026/inputs.csv.gz").iloc[0].to_dict()
        original, state = a.step(row)
        changed, _ = b.step(row)
        self.assertEqual(original["bt_q50_k"], changed["bt_q50_k"])
        self.assertAlmostEqual(changed["bt_q50_k"], changed["lst_q50_k"], places=8)
        self.assertNotEqual(original["lst_q50_k"], changed["lst_q50_k"])
        with self.assertRaises(ValueError):
            b.step(
                dict(
                    row,
                    slot_utc=row["slot_utc"] + pd.Timedelta(minutes=15),
                    obs_mid_utc=row["obs_mid_utc"] + pd.Timedelta(minutes=15),
                ),
                state,
            )


if __name__ == "__main__":
    unittest.main()
