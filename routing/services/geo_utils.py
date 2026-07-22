"""Small geo helpers shared by the routing/optimizer services."""
import numpy as np

EARTH_RADIUS_MILES = 3958.8


def haversine_miles(lat1, lon1, lat2, lon2):
    """
    Vectorized haversine distance in miles.
    Inputs can be scalars or numpy arrays (broadcastable).
    """
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = np.sin(dlat / 2.0) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin(dlon / 2.0) ** 2
    c = 2 * np.arcsin(np.minimum(1.0, np.sqrt(a)))
    return EARTH_RADIUS_MILES * c


def cumulative_distances_miles(coords):
    """
    coords: list of (lat, lon) in route order.
    Returns numpy array of cumulative distance (miles) at each coord,
    starting at 0.
    """
    coords = np.array(coords)
    if len(coords) < 2:
        return np.zeros(len(coords))
    lat1, lon1 = coords[:-1, 0], coords[:-1, 1]
    lat2, lon2 = coords[1:, 0], coords[1:, 1]
    seg_dist = haversine_miles(lat1, lon1, lat2, lon2)
    cum = np.concatenate([[0.0], np.cumsum(seg_dist)])
    return cum
