"""C13 emissivity providers. Spatial libraries are loaded only for the footprint calculation."""

import json
from pathlib import Path

import numpy as np
import pandas as pd


def resolve(spec, pixel, base):
    if spec["pixel_id"] != pixel:
        raise ValueError("Emissivity and geometry pixel IDs differ")
    if "value" in spec:
        epsilon = float(spec["value"])
    else:
        result = from_aster(
            base / spec["aster"], base / spec["footprints"], pixel, base / spec["weights"]
        )
        epsilon = result["emissivity"]
    if not 0 < epsilon <= 1:
        raise ValueError("Expected 0 < C13 emissivity <= 1")
    return epsilon


def footprint(path, pixel):
    from shapely.geometry import shape

    records = json.loads(Path(path).read_text(encoding="utf-8"))["features"]
    (feature,) = [r for r in records if r["properties"]["pixel_id"] == pixel]
    geom = shape(feature["geometry"])
    if not geom.is_valid or geom.is_empty:
        raise ValueError("Invalid pixel footprint")
    return geom


def edges(values):
    d = np.diff(values)
    return np.r_[values[0] - d[0] / 2, (values[1:] + values[:-1]) / 2, values[-1] + d[-1] / 2]


def crop(tile, geom):
    """Extract a bounding rectangle from one AG100 v003 tile, keeping native integer data."""
    import h5py

    west, south, east, north = geom.bounds
    with h5py.File(tile, "r") as f:
        y = edges(f["Geolocation/Latitude"][:, 0].astype(float))
        x = edges(f["Geolocation/Longitude"][0, :].astype(float))
        r = np.flatnonzero((y[:-1] > south) & (y[1:] < north))
        c = np.flatnonzero((x[:-1] < east) & (x[1:] > west))
        if not len(r) or not len(c):
            raise ValueError("Tile does not overlap footprint")
        rows, cols = slice(r[0], r[-1] + 1), slice(c[0], c[-1] + 1)
        return dict(
            x=x[c[0] : c[-1] + 2],
            y=y[r[0] : r[-1] + 2],
            mean=f["Emissivity/Mean"][:, rows, cols],
            count=f["Observations/NumObs"][rows, cols],
        )


def from_aster(tile, shapes, pixel, weights):
    """Area-weighted emissivity via ASTER bands 10–14, using the 273.15 K C13 weights."""
    import shapely as sh
    from pyproj import Transformer

    g = footprint(shapes, pixel)
    if Path(tile).suffix == ".npz":
        with np.load(tile, allow_pickle=False) as f:
            a = dict(f)
    else:
        a = crop(tile, g)
    x, y = a["x"], a["y"]
    z = pd.read_csv(weights)
    w = (
        z.loc[z.temperature_K.eq(273.15), [f"ASTER_band{i}_weight" for i in range(10, 15)]]
        .to_numpy()
        .reshape(5)
    )
    if not np.isclose(w.sum(), 1) or np.any(w < 0):
        raise ValueError("Invalid spectral weights")
    b = a["mean"].reshape(5, -1).T * 0.001
    r, c = np.indices(a["count"].shape).reshape(2, -1)
    cells = sh.box(x[c], y[r + 1], x[c + 1], y[r])
    epsg = (32600 if g.centroid.y >= 0 else 32700) + int((g.centroid.x + 180) // 6) + 1
    proj = Transformer.from_crs(4326, epsg, always_xy=True)

    def area(features):
        return sh.area(sh.transform(features, lambda xy: np.column_stack(proj.transform(*xy.T))))

    areas = area(sh.intersection(cells, g))
    if not np.isclose(areas.sum(), area(g), rtol=2e-5):
        raise ValueError("Single input tile must cover the full footprint")
    valid = (areas > 0) & (a["count"].ravel() > 0) & ((b[:, w > 0] > 0) & (b[:, w > 0] <= 1)).all(axis=1)
    if not valid.any():
        raise ValueError("No valid ASTER samples")
    return dict(
        pixel_id=pixel,
        emissivity=float(np.average(b[valid] @ w, weights=areas[valid])),
        coverage_fraction=float(areas[valid].sum() / areas.sum()),
        valid_cells=int(valid.sum()),
    )
