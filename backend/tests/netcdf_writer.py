"""A classic netCDF (CDF-1) writer for tests: just enough to make files laid out like
NMME's (fixed dimensions, float and double variables, text attributes)."""

from __future__ import annotations

import struct
from typing import Any

import numpy as np

_TYPES = {np.dtype(">f4"): 5, np.dtype(">f8"): 6, np.dtype(">i4"): 4, np.dtype(">i2"): 3}


def _pad(b: bytes) -> bytes:
    return b + b"\x00" * (-len(b) % 4)


def _name(s: str) -> bytes:
    raw = s.encode()
    return struct.pack(">I", len(raw)) + _pad(raw)


def _attrs(attrs: dict[str, Any]) -> bytes:
    if not attrs:
        return struct.pack(">II", 0, 0)
    out = struct.pack(">II", 12, len(attrs))
    for k, v in attrs.items():
        out += _name(k)
        if isinstance(v, str):
            raw = v.encode()
            out += struct.pack(">II", 2, len(raw)) + _pad(raw)
        else:
            a = np.atleast_1d(np.asarray(v, ">f4"))
            out += struct.pack(">II", 5, a.size) + _pad(a.tobytes())
    return out


def write(
    dims: dict[str, int],
    variables: dict[str, tuple[tuple[str, ...], np.ndarray, dict[str, Any]]],
) -> bytes:
    """A file with these dimensions and variables (dimension names, values, attributes),
    values stored big-endian as float32 unless given as float64."""
    names = list(dims)
    datas = []
    for _, (vd, values, _) in variables.items():
        a = np.asarray(values)
        a = a.astype(">f8") if a.dtype == np.float64 and a.ndim == 1 else a.astype(">f4")
        assert a.shape == tuple(dims[d] for d in vd), (a.shape, vd)
        datas.append(a)

    def header(begins: list[int]) -> bytes:
        h = b"CDF\x01" + struct.pack(">I", 0)
        h += struct.pack(">II", 10, len(dims))
        for k, n in dims.items():
            h += _name(k) + struct.pack(">I", n)
        h += struct.pack(">II", 0, 0)
        h += struct.pack(">II", 11, len(variables))
        for (k, (vd, _, attrs)), a, b in zip(variables.items(), datas, begins, strict=True):
            h += _name(k) + struct.pack(">I", len(vd))
            h += b"".join(struct.pack(">I", names.index(d)) for d in vd)
            h += _attrs(attrs)
            size = len(_pad(a.tobytes()))
            h += struct.pack(">III", _TYPES[a.dtype], size, b)
        return h

    size = len(header([0] * len(datas)))
    begins, at = [], size
    for a in datas:
        begins.append(at)
        at += len(_pad(a.tobytes()))
    return header(begins) + b"".join(_pad(a.tobytes()) for a in datas)


def nmme_file(
    lats: np.ndarray, lons: np.ndarray, months_since_1960: list[int], fcst: np.ndarray, units: str
) -> bytes:
    """A file laid out like NMME's: lon (0..360), lat (north first), target, fcst."""
    return write(
        {"lon": lons.size, "lat": lats.size, "target": len(months_since_1960), "initial_time": 1},
        {
            "lon": (("lon",), lons.astype(np.float32), {"units": "degrees_east"}),
            "lat": (("lat",), lats.astype(np.float32), {"units": "degrees_north"}),
            "target": (
                ("target",),
                np.asarray(months_since_1960, np.float32),
                {"units": "months since 1960-01-02 21:00:00"},
            ),
            "initial_time": (
                ("initial_time",),
                np.asarray([months_since_1960[0]], np.float32),
                {"units": "months since 1960-01-02 21:00:00"},
            ),
            "fcst": (("target", "lat", "lon"), fcst.astype(np.float32), {"units": units}),
        },
    )
