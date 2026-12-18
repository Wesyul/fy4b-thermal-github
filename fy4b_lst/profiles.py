"""Hourly ERA5 and ERA5-Land fields interpolated to the AGRI pixel and observation time."""

import numpy as np
import pandas as pd

LEVELS = np.array(
    [
        1,
        2,
        3,
        5,
        7,
        10,
        20,
        30,
        50,
        70,
        100,
        125,
        150,
        175,
        200,
        225,
        250,
        300,
        350,
        400,
        450,
        500,
        550,
        600,
        650,
        700.0,
    ]
)


def interp_logp(pressure, values, target):
    pressure, values, target = map(lambda x: np.asarray(x, float), (pressure, values, target))
    good = np.isfinite(pressure) & (pressure > 0) & np.isfinite(values)
    if good.sum() < 2:
        return np.full_like(target, np.nan)
    p, v = pressure[good], values[good]
    order = np.argsort(p)
    return np.interp(np.log(target), np.log(p[order]), v[order], left=np.nan, right=np.nan)


def _point_variable(files, variable, target, times, levels):
    """Bilinear horizontal and linear time interpolation, without extrapolation."""
    import xarray as xr

    parts = []
    times = pd.DatetimeIndex(times).tz_convert(None)
    for path in files:
        with xr.open_dataset(path) as ds:
            if variable not in ds:
                continue
            d = ds[variable]
            rename = {
                k: v
                for k, v in [
                    ("time", "valid_time"),
                    ("level", "pressure_level"),
                    ("z_level", "pressure_level"),
                ]
                if k in d.dims and k != v
            }
            d = d.rename(rename)
            if "pressure_level" in d.dims:
                d = d.sel(pressure_level=levels)
            for coord in ("latitude", "longitude"):
                if coord not in d.dims:
                    continue
                x = float(getattr(target, coord))
                a = np.sort(d[coord].values)
                if coord == "longitude" and a.max() > 180:
                    x = x % 360
                if x in a:
                    d = d.sel({coord: x})
                else:
                    i = a.searchsorted(x)
                    if i in (0, len(a)):
                        raise ValueError(f"Target {coord} outside ERA grid")
                    d = d.sel({coord: a[i - 1 : i + 1]}).interp({coord: x})
            d = d.reset_coords(drop=True)
            parts.append(d.load())
    if not parts:
        raise ValueError(f"Missing ERA5 variable {variable}")
    data = xr.concat(parts, dim="valid_time").sortby("valid_time") if len(parts) > 1 else parts[0]
    index = pd.DatetimeIndex(data.valid_time.values)
    if index.has_duplicates:
        raise ValueError(f"Duplicate {variable} times; consolidate overlapping files explicitly")
    needed = times.floor("h").unique().union(times.ceil("h").unique())
    if len(needed.difference(index)):
        raise ValueError(f"Missing temporal interpolation brackets for {variable}")
    result = data.sel(valid_time=needed).interp(valid_time=times.to_numpy())
    if not np.isfinite(result.values).all():
        raise ValueError(f"Nonfinite/extrapolated {variable}; check spatial and pressure coverage")
    return result


def atmosphere(d, geo, pressure, land, surface_levels=None):
    # Extra ERA5 levels may be supplied for targets outside the paper altitude range.
    surface_levels = np.asarray(
        surface_levels if surface_levels is not None else np.arange(400, 701, 50), float
    )
    if len(surface_levels) < 2 or not np.all(np.diff(surface_levels) > 0):
        raise ValueError("Expected ascending geopotential pressure levels")
    profile_levels = np.union1d(LEVELS[LEVELS < surface_levels[0]], surface_levels)
    times = pd.DatetimeIndex(d.obs_mid_utc)

    def point(key):
        return _point_variable(
            land if key in ("t2m", "skt") else pressure,
            key,
            geo,
            times,
            surface_levels if key == "z" else profile_levels,
        )

    height = point("z").transpose("valid_time", "pressure_level").values / 9.80665
    temp = point("t").transpose("valid_time", "pressure_level").values
    humidity = point("q").transpose("valid_time", "pressure_level").values
    skin = point("skt").values
    air = point("t2m").values
    ps = []
    for z in height:
        order = np.argsort(z)
        alt = geo.footprint_mean_elevation_m
        if not z.min() < alt < z.max():
            raise ValueError(
                "Height not bracketed by ERA5. Extend surface_levels_hpa and supply matching t, q and z"
            )
        ps.append(np.exp(np.interp(alt, z[order], np.log(surface_levels[order]))))
    if not ((skin > 120) & (skin < 360) & (air > 150) & (air < 350)).all():
        raise ValueError("Check 2 m and skin temperature (K)")
    if not ((temp > 150) & (temp < 350)).all():
        raise ValueError("Check ERA5 profile temperature (K)")
    return dict(
        ps=np.asarray(ps),
        levels=profile_levels,
        temp=temp,
        humidity=humidity,
        skin=skin,
        air=air,
        geometry=np.array([geo.latitude, geo.longitude, geo.footprint_mean_elevation_m / 1000]),
        angle=geo.satellite_zenith_deg,
        cloud=d.cloud_top_pressure_hpa.to_numpy(float),
        dates=np.array([[v.year, v.month, v.day, v.hour, v.minute, v.second] for v in times], np.int32),
    )
