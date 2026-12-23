"""Reads classic netCDF files (versions 1 and 2), the format NOAA's MADIS files are in: a
header that says where each variable is, then the numbers, big-endian. Only what those
files need: whole variables, fixed or one value (or row) a record."""

from __future__ import annotations

import struct
from dataclasses import dataclass

import numpy as np

# netCDF's type numbers: byte, char, short, int, float, double.
TYPES = {1: ">i1", 2: "S1", 3: ">i2", 4: ">i4", 5: ">f4", 6: ">f8"}
MAX_LIST = 10_000  # dimensions, variables or attributes in one list: more is a broken file


@dataclass(frozen=True)
class _Var:
    dims: list[int]
    dtype: np.dtype
    size: int  # bytes, or bytes a record
    offset: int


class NetCDF3:
    """A file in memory. Raises ValueError for anything that isn't a whole classic file."""

    def __init__(self, data: bytes) -> None:
        if data[:3] != b"CDF" or data[3:4] not in (b"\x01", b"\x02"):
            raise ValueError("not a classic netCDF file")
        self._data = data
        self._at = 4
        self._wide = data[3] == 2  # 64-bit offsets
        try:
            self.records = self._int()
            self._dims = [(self._name(), self._int()) for _ in range(self._count())]
            self._skip_attributes()
            self._vars = dict(self._var() for _ in range(self._count()))
        except (struct.error, IndexError, KeyError) as e:
            raise ValueError(f"netCDF header cut short: {e}") from e
        self._record_size = sum(v.size for v in self._vars.values() if self._by_record(v))

    def _int(self) -> int:
        (n,) = struct.unpack_from(">i", self._data, self._at)
        self._at += 4
        return int(n)

    def _count(self) -> int:
        """A list's length, after the number that says what it lists."""
        self._int()
        n = self._int()
        if not 0 <= n <= MAX_LIST:
            raise ValueError(f"netCDF header: a list of {n}")
        return n

    def _name(self) -> str:
        n = self._int()
        text = self._data[self._at : self._at + n].decode("latin-1")
        self._pass(n)
        return text

    def _pass(self, n: int) -> None:
        """Skip `n` bytes and the padding to a multiple of four."""
        if n < 0:
            raise ValueError("netCDF header: a negative length")
        self._at += (n + 3) // 4 * 4

    def _skip_attributes(self) -> None:
        for _ in range(self._count()):
            self._name()
            size = np.dtype(TYPES[self._int()]).itemsize
            self._pass(self._int() * size)

    def _var(self) -> tuple[str, _Var]:
        name = self._name()
        dims = [self._int() for _ in range(self._int())]
        self._skip_attributes()
        dtype, size = np.dtype(TYPES[self._int()]), self._int()
        if self._wide:
            (offset,) = struct.unpack_from(">q", self._data, self._at)
            self._at += 8
        else:
            offset = self._int()
        if any(not 0 <= d < len(self._dims) for d in dims):
            raise ValueError(f"netCDF variable {name}: no such dimension")
        return name, _Var(dims, dtype, size, int(offset))

    def _by_record(self, v: _Var) -> bool:
        return bool(v.dims) and self._dims[v.dims[0]][1] == 0

    def __contains__(self, name: str) -> bool:
        return name in self._vars

    def numbers(self, name: str) -> np.ndarray:
        """A variable, a row a record."""
        if name not in self._vars:
            raise ValueError(f"no {name} in the file")
        v = self._vars[name]
        rows = self._by_record(v)
        shape = [self._dims[d][1] for d in (v.dims[1:] if rows else v.dims)]
        count = int(np.prod(shape, dtype=np.int64)) if shape else 1
        width = count * v.dtype.itemsize
        n, step = (self.records, self._record_size) if rows else (1, 0)
        end = v.offset + (n - 1) * step + width
        if n < 0 or v.offset < 0 or (rows and step < width) or (n and end > len(self._data)):
            raise ValueError(f"netCDF file cut short at {name}")
        raw = b"".join(
            self._data[v.offset + i * step : v.offset + i * step + width] for i in range(n)
        )
        return np.frombuffer(raw, v.dtype).reshape([n, *shape] if rows else shape)

    def words(self, name: str) -> list[str]:
        """A variable of characters, one string a record."""
        rows = self.numbers(name)
        if rows.dtype.kind != "S":
            raise ValueError(f"{name} isn't text")
        if rows.ndim < 2:
            return [c.decode("latin-1") for c in rows.tolist()]
        return [
            b"".join(c or b"\0" for c in row).split(b"\0")[0].decode("latin-1").strip()
            for row in rows.tolist()
        ]
