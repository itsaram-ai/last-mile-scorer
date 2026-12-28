"""Distance between two points on the Earth.

Usage:  python src/geo.py      (runs three small tests)
"""
import numpy as np

EARTH_RADIUS_KM = 6371.0


def haversine_km(lat1, lon1, lat2, lon2):
    """Straight-line distance in km between two points given in degrees.

    It uses numpy, so lat2 and lon2 can also be long lists of points: you get one distance for each.
    """
    lat1, lon1, lat2, lon2 = np.radians(lat1), np.radians(lon1), np.radians(lat2), np.radians(lon2)
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    # The haversine formula: `a` measures how far apart the points are on the curved surface.
    a = np.sin(dlat / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(a))


def run_tests():
    checks = [
        ("a point is 0 km from itself", haversine_km(51.5, -0.1, 51.5, -0.1), 0),
        ("1 degree north is about 111 km", haversine_km(51.0, 0.0, 52.0, 0.0), 111.2),
        ("London to Paris is about 344 km", haversine_km(51.5074, -0.1278, 48.8566, 2.3522), 343.6),
    ]
    for name, got, expected in checks:
        print(f"{'PASS' if abs(got - expected) < 0.5 else 'FAIL'}  {name} (got {got:.1f})")


if __name__ == "__main__":
    run_tests()
