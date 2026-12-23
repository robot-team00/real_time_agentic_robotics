"""Camera geometry for the perception aids of the real-time variants.

Everything here is a pinhole model on calibrated RGB cameras: no depth image
and no learned model. A camera is ``(K, T)``: the 3x3 intrinsic matrix for the
image as the model sees it, and the 4x4 camera-to-world transform.

``AXES`` turns a point in the camera's own frame into the vision frame the
intrinsics assume (x right, y down, z forward). The simulator's cameras follow
the USD convention (x right, y up, looking along -z).
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

AXES = np.diag([1.0, -1.0, -1.0])
_NEAR_M = 0.02


def scaled_intrinsics(K: np.ndarray, width: int, height: int) -> np.ndarray:
    """Intrinsics for an image of this size, given ones whose centre is the image centre."""
    K = np.asarray(K, dtype=np.float64)
    scale = width / (2.0 * K[0, 2])
    out = K.copy()
    out[0, 0] *= scale
    out[1, 1] *= scale
    out[0, 2] = width / 2.0
    out[1, 2] = height / 2.0
    return out


def project(K: np.ndarray, T: np.ndarray, point: Sequence[float]) -> tuple[float, float] | None:
    """Pixel (u right, v down) of a world point, or None when it is behind the camera."""
    T = np.asarray(T, dtype=np.float64)
    local = AXES @ (T[:3, :3].T @ (np.asarray(point, dtype=np.float64) - T[:3, 3]))
    if local[2] < _NEAR_M:
        return None
    return (
        float(K[0, 0] * local[0] / local[2] + K[0, 2]),
        float(K[1, 1] * local[1] / local[2] + K[1, 2]),
    )


def pixel_ray(K: np.ndarray, T: np.ndarray, u: float, v: float) -> tuple[np.ndarray, np.ndarray]:
    """World-frame origin and unit direction of the ray through a pixel."""
    T = np.asarray(T, dtype=np.float64)
    direction = np.array([(u - K[0, 2]) / K[0, 0], (v - K[1, 2]) / K[1, 1], 1.0])
    direction = T[:3, :3] @ (AXES @ direction)
    return T[:3, 3].copy(), direction / np.linalg.norm(direction)


def triangulate(
    first: tuple[np.ndarray, np.ndarray], second: tuple[np.ndarray, np.ndarray]
) -> tuple[np.ndarray, float] | None:
    """Midpoint of the shortest segment between two rays, and that segment's length."""
    (o1, d1), (o2, d2) = first, second
    b = float(d1 @ d2)
    denominator = 1.0 - b * b
    if denominator < 1e-6:
        return None
    w = o1 - o2
    s = (b * float(d2 @ w) - float(d1 @ w)) / denominator
    t = (float(d2 @ w) - b * float(d1 @ w)) / denominator
    if s <= 0.0 or t <= 0.0:
        return None
    p1, p2 = o1 + s * d1, o2 + t * d2
    return (p1 + p2) / 2.0, float(np.linalg.norm(p1 - p2))


def on_plane(ray: tuple[np.ndarray, np.ndarray], z: float) -> np.ndarray | None:
    """Where a ray meets the horizontal plane at height z."""
    origin, direction = ray
    if abs(direction[2]) < 1e-6:
        return None
    s = (z - origin[2]) / direction[2]
    if s <= 0.0:
        return None
    return origin + s * direction


def draw_cross(
    image: np.ndarray, u: float, v: float, color: Sequence[int], arm: int = 9
) -> bool:
    """Draw a cross with a dark outline, in place. False when the pixel is outside."""
    height, width = image.shape[:2]
    col, row = int(round(u)), int(round(v))
    if not (0 <= col < width and 0 <= row < height):
        return False
    for thickness, paint in ((2, (0, 0, 0)), (1, tuple(color))):
        half = thickness - 1
        r0, r1 = max(0, row - arm), min(height, row + arm + 1)
        c0, c1 = max(0, col - arm), min(width, col + arm + 1)
        image[r0:r1, max(0, col - half) : min(width, col + half + 1)] = paint
        image[max(0, row - half) : min(height, row + half + 1), c0:c1] = paint
    return True
