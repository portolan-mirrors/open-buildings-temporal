"""The three bands of every GeoTIFF, as STAC 1.1 band objects.

Descriptions follow Google's Earth Engine catalog entry and dataset page. The
values are stored as physical quantities: no scale factor or offset (the
manifests and the GeoTIFFs declare none), so raster:scale is 1 and
raster:offset 0.
"""

from common import BANDS, NODATA

BAND_DOCS = {
    "building_fractional_count": {
        "description": (
            "Source data for deriving building counts for a given area (the publisher's words). "
            "Summing it over an area estimates the number of buildings there; see the collection "
            "guide for the caveats. Non-negative, at most about 0.02 per half-metre pixel."),
        "statistics": {"minimum": 0, "maximum": 0.0216},
    },
    "building_height": {
        "description": (
            "Building height above the terrain in metres, 0 to 100 m (heights are capped at 100 m). "
            "A relative measure, not an elevation. In the tiles this mirror sampled it is 0 wherever "
            "building_presence is below 0.1, but the publisher says to use it only together with the "
            "presence band: mask pixels with low presence first."),
        "unit": "m",
        "statistics": {"minimum": 0, "maximum": 100},
    },
    "building_presence": {
        "description": (
            "Model confidence, 0 to 1, that the pixel is part of a building. Uncalibrated: use it "
            "for ranking and thresholding, not as a probability. The technical report's best "
            "thresholds are 0.34 to 0.45 by region (its Table 11)."),
        "statistics": {"minimum": 0, "maximum": 1},
    },
}


def bands_json():
    out = []
    for name in BANDS:
        d = BAND_DOCS[name]
        b = {"name": name, "description": d["description"], "data_type": "float32", "nodata": NODATA,
             "raster:scale": 1.0, "raster:offset": 0.0, "raster:spatial_resolution": 0.5,
             "statistics": d["statistics"]}
        if "unit" in d:
            b["unit"] = d["unit"]
        out.append(b)
    return out


