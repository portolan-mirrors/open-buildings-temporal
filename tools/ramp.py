"""The colour ramps of the overview COGs, shared by tools/make_overview.py and the style docs.

Each ramp lists the lower bound of each class. Below the first break a pixel
is transparent.
"""

import numpy as np

# (lower bound in buildings per km^2, RGB). Sequential, light to dark.
DENSITY_RAMP = (
    (1, (255, 245, 204)),
    (10, (254, 217, 118)),
    (50, (253, 141, 60)),
    (200, (227, 26, 28)),
    (1000, (177, 0, 38)),
    (3000, (103, 0, 13)),
)


def colorize(values, ramp):
    """RGBA uint8 bands (4, H, W) for a float array; NaN and values below the first break are transparent."""
    h, w = values.shape
    out = np.zeros((4, h, w), dtype=np.uint8)
    v = np.where(np.isfinite(values), values, -np.inf)
    for lo, rgb in ramp:
        m = v >= lo
        for i in range(3):
            out[i][m] = rgb[i]
        out[3][m] = 255
    return out

# Unmasked mean building height over all ground (m): an estimate of built
# volume per m^2 of ground (m^3/m^2), where height is 0 off buildings (as in
# the tiles this mirror sampled). Sequential, purple.
VOLUME_RAMP = (
    (0.01, (237, 248, 251)),
    (0.05, (191, 211, 230)),
    (0.2, (158, 188, 218)),
    (0.5, (140, 150, 198)),
    (1, (136, 86, 167)),
    (3, (129, 15, 124)),
)


# Change in the summed fractional count per km^2 between two years.
# (lower bound, RGB); the band between -10 and +10 is transparent.
CHANGE_RAMP = (
    (float("-inf"), (33, 102, 172)),
    (-200, (103, 169, 207)),
    (-50, (209, 229, 240)),
    (-10, None),
    (10, (253, 219, 199)),
    (50, (239, 138, 98)),
    (200, (178, 24, 43)),
)


def colorize_change(values, ramp):
    """RGBA uint8 bands for a change array; NaN and classes whose colour is None are transparent."""
    h, w = values.shape
    out = np.zeros((4, h, w), dtype=np.uint8)
    finite = np.isfinite(values)
    for k, (lo, rgb) in enumerate(ramp):
        hi = ramp[k + 1][0] if k + 1 < len(ramp) else np.inf
        m = finite & (values >= lo) & (values < hi)
        if rgb is None:
            continue
        for i in range(3):
            out[i][m] = rgb[i]
        out[3][m] = 255
    return out
