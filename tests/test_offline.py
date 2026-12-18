"""Public checks. Linear toy radiances are isolated from the paper data and results."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

from fy4b_lst.estimation import transition
from fy4b_lst.paper import BASE, REF, durations, paper_cases
from fy4b_lst.pipeline import FIELDS, Estimator, State
from fy4b_lst.radiance import check_parameters, save_luts
from reproduce import reference_curves, verify_inputs


class PublicTests(unittest.TestCase):
    def test_reference_results(self):
        verify_inputs()
        curves = reference_curves()
        self.assertEqual(len(curves), 6)
        for d in curves.values():
            self.assertEqual(len(d), 1440)
            self.assertTrue(d.local_slot.diff().iloc[1:].eq(pd.Timedelta(minutes=15)).all())
            for tag in ("bt", "lst"):
                self.assertTrue((d[tag + "_q05_k"] <= d[tag + "_q50_k"]).all())
                self.assertTrue((d[tag + "_q50_k"] <= d[tag + "_q95_k"]).all())
        pd.testing.assert_frame_equal(
            durations(curves), pd.read_csv(REF / "durations.csv"), check_exact=True
        )

    def test_acquisition_index(self):
        frames = pd.read_csv(BASE / "acquisitions.csv.gz", dtype={"frame_key": str})
        self.assertEqual(list(frames), ["case", "frame_key"])
        for key, d in reference_curves().items():
            scheduled = pd.to_datetime(
                frames[frames.case == key].frame_key, format="%Y%m%d%H%M%S", utc=True
            ).dt.round("15min")
            native = pd.to_datetime(d.loc[d.native_frame, "slot_utc"], format="mixed", utc=True)
            self.assertEqual(list(scheduled[scheduled >= d.local_slot.min()]), list(native))

    def test_absent_srf(self):
        with TemporaryDirectory() as folder:
            p = Path(folder)
            (p / "sha256.json").write_bytes((BASE.parents[1] / "parameters/sha256.json").read_bytes())
            with self.assertRaisesRegex(FileNotFoundError, "downloads.md"):
                check_parameters(p)
            self.assertFalse((p / "agri/agri_c13_c14_luts.npz").exists())

    def test_transition(self):
        model = {"phi_per_15min": 0.5, "process_variance_k2_per_15min": 2.0}
        a, b = transition(270, 4, 260, 265, 1, model)
        self.assertEqual(transition(a, b, 265, 268, 1, model), transition(270, 4, 260, 268, 2, model))

    def test_synthetic_cloud_and_checkpoint(self):
        # Artificial identity response for numerical checks only.
        with TemporaryDirectory() as folder:
            file = Path(folder) / "identity.npz"
            axis = np.arange(150.0, 361.0)
            save_luts({j: (axis, axis) for j in (13, 14)}, file)
            cfg = dict(paper_cases()["gyirong_2026"], lut=str(file), slots=3)
            estimator = Estimator(cfg, BASE)
            start = pd.Timestamp(cfg["start_utc"])
            rows = []
            for i in range(3):
                t = start + i * pd.Timedelta(minutes=15)
                rows.append(
                    dict(
                        pixel_id=estimator.pixel,
                        slot_utc=t,
                        obs_mid_utc=t,
                        frame_key=t.strftime("%Y%m%d%H%M%S") if i < 2 else None,
                        skin_temperature_k=275.0,
                        c13_down=220.0,
                        preliminary_evidence="A_strict_clear" if i == 0 else "B_candidate_good_cloud_QA",
                        cbm24=False,
                        cloud_pressure_from_product=i == 1,
                        observation_time_is_nominal_fallback=False,
                        cloud_top_pressure_hpa=350.0,
                        surface_pressure_hpa=550.0,
                        c13_toa_bt_k=265.0,
                        c14_toa_bt_k=264.0,
                        c13_tau=0.9,
                        c14_tau=0.9,
                        c13_up_rad=18.0,
                        c14_up_rad=18.0,
                        c13_cloud_rad=235.0,
                        c14_cloud_rad=232.0,
                    )
                )
            batch, _ = estimator.run(pd.DataFrame(rows))
            self.assertEqual(batch.updated.tolist(), [True, True, False])
            self.assertTrue(np.isfinite(batch[FIELDS]).all().all())
            state = None
            for i, row in enumerate(rows):
                result, state = estimator.step(row, state)
                state = State.load(state.dump())
                np.testing.assert_allclose(
                    [result[k] for k in FIELDS], batch.loc[i, FIELDS].to_numpy(float), atol=1e-10, rtol=0
                )
            with self.assertRaises(ValueError):
                estimator.step(rows[-1], state)
