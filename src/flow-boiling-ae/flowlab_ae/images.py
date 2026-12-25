"""Moving vapor from short bursts of high-speed frames.

A pixel is moving when the standard deviation of its gray level over a burst exceeds
a limit set above the noise before heating. The method detects moving liquid-vapor
interfaces. It does not detect stationary vapor and is not a void fraction.
"""
from __future__ import annotations

import struct

import numpy as np

MOVING_LIMIT = 9.0   # gray levels, 10-bit images


def read_cine_burst(path, first: int, count: int = 8, stride: int = 1) -> np.ndarray:
    """Read frames from a 10-bit packed Phantom .cine file (needs the pycine package)."""
    from pycine.file import read_header

    h = read_header(str(path))
    b, offset = h["bitmapinfoheader"], h["pImage"]
    w, hgt = b.biWidth, b.biHeight
    out = np.empty((count, hgt, w), np.uint16)
    with open(path, "rb") as f:
        for k in range(count):
            f.seek(offset[first + k * stride])
            note = struct.unpack("I", f.read(4))[0]
            f.seek(note - 4, 1)
            d = np.frombuffer(f.read(w * hgt * 5 // 4), np.uint8).astype(np.uint16).reshape(-1, 5)
            p = np.empty((len(d), 4), np.uint16)
            p[:, 0] = d[:, 0] << 2 | d[:, 1] >> 6
            p[:, 1] = (d[:, 1] & 63) << 4 | d[:, 2] >> 4
            p[:, 2] = (d[:, 2] & 15) << 6 | d[:, 3] >> 2
            p[:, 3] = (d[:, 3] & 3) << 8 | d[:, 4]
            out[k] = p.reshape(hgt, w)
    return out


def burst_std(frames) -> np.ndarray:
    return np.asarray(frames, np.float32).std(0, ddof=1)


def moving_pixel_fraction(std, roi=np.s_[:, :], limit=MOVING_LIMIT) -> float:
    """Moving-pixel fraction: percentage of moving pixels in a region of interest."""
    return float((np.asarray(std)[roi] > limit).mean() * 100)


def channel_rows(std, first_row=150.0, pitch=11.45, channels=28, columns=slice(240, 400)) -> np.ndarray:
    """Locate the channel centerlines from bursts with vigorous boiling (n, rows, columns).

    The channel pitch in pixels is known from the image scale. The offset is the one that
    gives the largest difference in pixel motion between the channels and the walls.
    """
    q = np.asarray(std, np.float32)[:, :, columns].mean((0, 2))
    n = np.arange(channels)

    def band(start):
        c = (first_row + start + pitch * n).astype(int)
        return q[np.clip(c[:, None] + np.arange(-2, 3), 0, len(q) - 1)].mean()

    shift = max(np.arange(-6, 12, .5), key=lambda o: (band(o) - band(o + pitch / 2), o))
    return first_row + shift + pitch * n


def active_channel_length(std, rows, segments=None, segment_px=11, share=.25, limit=MOVING_LIMIT) -> float:
    """Vapor-active channel length: percentage of channel length with moving vapor. One segment is about 1 mm long."""
    if segments is None:
        segments = np.arange(82, 404, 11.5).astype(int)
    on = np.asarray(std) > limit
    a = np.array([[on[int(round(y)) - 2:int(round(y)) + 3, x:x + segment_px].mean() for x in segments] for y in rows])
    return float((a > share).mean() * 100)
