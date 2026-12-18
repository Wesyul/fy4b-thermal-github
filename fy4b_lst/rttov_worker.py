"""RTTOV 14.1 subprocess. Only NumPy and the external pyrttov wrapper are needed here."""

import sys

import numpy as np


def simulate(a, coefficient):
    import pyrttov

    model = pyrttov.Rttov()
    model.FileCoef = str(coefficient)
    for key in ("StoreRad", "StoreRad2", "StoreTrans", "StoreEmisRefl"):
        setattr(model.Options, key, True)
    for key in ("Verbose", "VerboseWrapper", "O3Data", "CO2Data", "Lambertian"):
        setattr(model.Options, key, False)
    model.Options.NprofsPerCall = 128
    model.loadInst((13, 14))
    levels, ps = a["levels"], a["ps"]
    cloud = a["cloud"]
    sizes = (levels[None, :] < ps[:, None] - 1e-6).sum(axis=1)
    valid = (cloud >= 50) & (cloud <= 1100) & (cloud < ps - 1e-3)
    out = {
        k: np.full(len(ps), np.nan)
        for k in (
            "c13_down",
            "c13_tau",
            "c14_tau",
            "c13_up_rad",
            "c14_up_rad",
            "c13_cloud_rad",
            "c14_cloud_rad",
        )
    }
    for length in np.unique(sizes):
        idx = np.flatnonzero(sizes == length)
        p = levels[:length]
        mid = np.sqrt(p[:-1] * p[1:])
        half = np.r_[max(1e-3, p[0] ** 2 / mid[0]), mid]
        for first in range(0, len(idx), 128):
            ix = idx[first : first + 128]
            n = len(ix)
            pr = pyrttov.Profiles(n, int(length) + 1, 1)
            pr.GasUnits = pyrttov.gasUnitType("kg_per_kg")
            pr.PHalf = np.column_stack((np.tile(half, (n, 1)), ps[ix]))
            pr.P = np.tile(p, (n, 1))
            pr.T = a["temp"][ix, :length]
            q = np.maximum(a["humidity"][ix, :length], 1e-9)
            pr.Q = q
            pr.DateTimes = a["dates"][ix]
            pr.Angles = np.tile([float(a["angle"]), 0, 0, 0], (n, 1))
            pr.SurfGeom = np.tile(a["geometry"], (n, 1))
            pr.SurfType = np.zeros((n, 1, 2), np.int32)
            pr.NearSurface = np.array([[[t, v, 0, 0, 100000]] for t, v in zip(a["air"][ix], q[:, -1])])
            pr.Skin = np.array([[[t, 35, 1, 0, 3, 5, 15, 0.1, 0.3]] for t in a["skin"][ix]])
            cp = np.where(valid[ix], cloud[ix], 0.5 * (p[0] + ps[ix]))
            pr.SimpleCloud = np.c_[cp, valid[ix].astype(float)]
            # Ancillary surface setting for RTTOV diagnostics. LST uses the pixel emissivity.
            emiss = np.full((5, n, 1, 2), -1.0)
            emiss[0, :, 0, :] = 0.98
            model.Profiles = pr
            model.SurfEmisRefl = emiss
            model.runDirect()
            out["c13_down"][ix] = model.Rad2DnClear[:, 0]
            for j, c in enumerate((13, 14)):
                out[f"c{c}_tau"][ix] = model.TauTotal[:, j]
                out[f"c{c}_up_rad"][ix] = model.Rad2Up[:, j, -1]
                out[f"c{c}_cloud_rad"][ix] = np.where(valid[ix], model.RadCloudy[:, j], np.nan)
    if not (np.isfinite(out["c13_down"]) & (out["c13_down"] > 0)).all():
        raise ValueError("Invalid clear-sky downwelling term")
    return dict(out, cloud_pressure_from_product=valid)


if __name__ == "__main__":
    with np.load(sys.argv[1], allow_pickle=False) as f:
        result = simulate(dict(f), sys.argv[2])
    np.savez(sys.argv[3], **result)
