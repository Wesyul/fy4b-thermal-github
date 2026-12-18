"""Band-integrated Planck lookup used by the production C13/C14 estimator.

Radiance is in mW m^-2 sr^-1 (cm^-1)^-1, averaged in wavenumber with the
AGRI spectral response. This is not a monochromatic central-wavelength LUT.
"""

from __future__ import annotations

import zipfile
from io import StringIO
from pathlib import Path

import numpy as np


def lookup_from_srf(source, channels=(13, 14)):
    source = Path(source)
    out = {}
    for channel in channels:
        name = f"FY4B_AGRI_SRF_CH{channel:02d}_Pub.txt"
        if source.is_dir():
            text = (source / name).read_text(encoding="utf-8", errors="replace")
        else:
            with zipfile.ZipFile(source) as archive:
                matches = [n for n in archive.namelist() if Path(n).name == name]
                if len(matches) != 1:
                    raise ValueError(f"Expected one SRF member {name}")
                text = archive.read(matches[0]).decode("utf-8", errors="replace")
        # Paper convention skips the header and the first three short-wave samples.
        # Both the archived LUT and the fitted coefficients use this exact grid.
        tab = np.loadtxt(StringIO(text), skiprows=4)
        wn0, response0 = 10000.0 / tab[:, 0], tab[:, 1]
        order = np.argsort(wn0)
        wn = np.linspace(wn0.min(), wn0.max(), 1001)
        response = np.interp(wn, wn0[order], response0[order])
        temperature = np.linspace(150.0, 360.0, 4201)
        planck = (
            1.191042e-5 * wn[None, :] ** 3 / np.expm1(1.4387752 * wn[None, :] / temperature[:, None])
        )
        integrate = np.trapezoid if hasattr(np, "trapezoid") else np.trapz
        radiance = integrate(planck * response[None, :], wn, axis=1) / integrate(response, wn)
        out[channel] = (temperature, radiance)
    return out


def save_luts(luts, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        path,
        **{f"{prefix}{c}": array for c, pair in luts.items() for prefix, array in zip(("t", "r"), pair)},
    )


def load_luts(path):
    if not Path(path).is_file():
        raise FileNotFoundError(
            f"Missing lookup table {path}. See docs/downloads.md and run python -m fy4b_lst srf."
        )
    with np.load(path, allow_pickle=False) as archive:
        result = {c: (archive[f"t{c}"].copy(), archive[f"r{c}"].copy()) for c in (13, 14)}
    for c, (t, r) in result.items():
        if (
            t.shape != r.shape
            or not np.isfinite([t, r]).all()
            or not (np.all(np.diff(t) > 0) and np.all(np.diff(r) > 0))
        ):
            raise ValueError(f"Nonmonotonic or nonfinite channel-{c} LUT")
    return result


def to_radiance(bt, channel, luts):
    return np.interp(bt, *luts[channel], left=np.nan, right=np.nan)


def to_bt(radiance, channel, luts):
    t, r = luts[channel]
    return np.interp(radiance, r, t, left=np.nan, right=np.nan)


def check_parameters(directory):
    """Generate local tables from either the NSMC ZIP or its two plain text files."""
    import hashlib
    import json
    from tempfile import TemporaryDirectory

    directory = Path(directory)
    hashes = json.loads((directory / "sha256.json").read_text(encoding="utf8"))
    agri = directory / "agri"
    agri.mkdir(parents=True, exist_ok=True)
    for rel, digest in hashes.items():
        if not rel.startswith("rttov/"):
            continue
        path = directory / rel
        if path.is_file():
            if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                raise ValueError(f"RTTOV file differs from the paper version: {rel}")
            print(f"Verified {rel}")
        elif path.suffix == ".dat":
            print(f"Raw runs will also need {path} or --coef. See docs/downloads.md.")
    names = [f"FY4B_AGRI_SRF_CH{c}_Pub.txt" for c in (13, 14)]
    archive = agri / "FY4B_AGRI_SRF.zip"
    with TemporaryDirectory() as temp:
        src = agri
        if archive.exists():
            src = Path(temp)
            with zipfile.ZipFile(archive) as z:
                for name in names:
                    members = [f for f in z.infolist() if Path(f.filename).name == name]
                    if len(members) != 1 or members[0].file_size > 10_000_000:
                        raise ValueError(f"Expected one NSMC response file {name} in {archive}")
                    (src / name).write_bytes(z.read(members[0]))
        for name in names:
            path = src / name
            if not path.is_file():
                raise FileNotFoundError(
                    f"Place FY4B_AGRI_SRF.zip or both C13/C14 text files in {agri}. See docs/downloads.md."
                )
            if hashlib.sha256(path.read_bytes()).hexdigest() != hashes["agri/" + name]:
                raise ValueError(
                    f"{name} differs from the paper version. Check the NSMC release and preserve original line endings."
                )
        tables = lookup_from_srf(src)
    output = agri / "agri_c13_c14_luts.npz"
    with TemporaryDirectory(dir=agri) as temp:
        tmp = Path(temp) / output.name
        save_luts(tables, tmp)
        for c, pair in load_luts(tmp).items():
            np.testing.assert_array_equal(pair, tables[c])
        tmp.replace(output)
    print("Verified NSMC C13/C14 input hashes and wrote", output)
