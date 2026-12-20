"""Tab 5: route geometry, wind effect, parachute drift, air density and blood cooling (no internet here)."""
import math

from .constants import (BLOOD_T_MAX, BLOOD_T_MIN, COOLING_DEFAULTS, EARTH_RADIUS_KM, KELVIN, R_AIR,
                        WIND_POWER_LAW_ALPHA)


def parse_point(text):
    """'31.25, 34.79' → (31.25, 34.79). Raises ValueError with a clear message."""
    try:
        lat, lon = (float(part) for part in str(text).replace(";", ",").split(","))
    except ValueError:
        raise ValueError(f"Write the position as 'latitude, longitude', for example 31.25, 34.79 (got '{text}').")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError(f"Position out of range: {lat}, {lon}.")
    return lat, lon


def haversine_km(start, end):
    """d = 2R · asin(√(sin²(Δφ/2) + cos φ₁ · cos φ₂ · sin²(Δλ/2)))"""
    (lat1, lon1), (lat2, lon2) = start, end
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def bearing_deg(start, end):
    """Direction of travel, degrees clockwise from north."""
    (lat1, lon1), (lat2, lon2) = start, end
    p1, p2, dl = math.radians(lat1), math.radians(lat2), math.radians(lon2 - lon1)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


def wind_components(speed, from_deg, track_deg):
    """Headwind (positive = against the drone) and crosswind for wind coming FROM from_deg."""
    angle = math.radians(from_deg - track_deg)
    return speed * math.cos(angle), speed * math.sin(angle)


def mean_wind(winds):
    """Vector mean of several (speed, from-direction) winds → (speed, from-direction)."""
    east = north = 0.0
    for speed, from_deg in winds:
        # the air moves TOWARD from_deg + 180°
        east += -speed * math.sin(math.radians(from_deg))
        north += -speed * math.cos(math.radians(from_deg))
    east, north = east / len(winds), north / len(winds)
    speed = math.hypot(east, north)
    direction = (math.degrees(math.atan2(-east, -north)) + 360) % 360 if speed > 1e-9 else 0.0
    return speed, direction


def wind_at_height(speed_10m, height, alpha=WIND_POWER_LAW_ALPHA):
    """v(h) = v₁₀ · (h / 10)^α"""
    return speed_10m * (height / 10.0) ** alpha


def flight_time_min(distance_km, airspeed, headwind):
    """Ground speed ≈ airspeed − headwind; flight time = distance / ground speed (inf if it can't fly)."""
    ground = airspeed - headwind
    if ground <= 0:
        return math.inf, ground
    return distance_km * 1000 / ground / 60, ground


def drift(drop_height, descent_speed, wind_speed, wind_from_deg):
    """The box drifts downwind (toward from + 180°) while under the parachute."""
    if descent_speed <= 0:
        raise ValueError("Descent speed must be greater than 0.")
    time_s = drop_height / descent_speed
    distance = wind_speed * time_s
    toward = math.radians(wind_from_deg + 180)
    return {"time": time_s, "distance": distance,
            "east": distance * math.sin(toward), "north": distance * math.cos(toward)}


def air_density(pressure_pa, temperature_c):
    """ρ = P / (R · T)"""
    return pressure_pa / (R_AIR * (temperature_c + KELVIN))


def cooling_limit(t_air, t_start=COOLING_DEFAULTS["t_start"], k=COOLING_DEFAULTS["k"]):
    """Minutes until the blood leaves 1–10 °C: t = −k · ln((T_limit − T_air) / (T_start − T_air)).

    Returns (minutes, limit °C); (inf, None) when the air is inside the allowed range.
    """
    if BLOOD_T_MIN <= t_air <= BLOOD_T_MAX:
        return math.inf, None
    limit = BLOOD_T_MAX if t_air > BLOOD_T_MAX else BLOOD_T_MIN
    if (limit - t_start) * (t_air - t_start) <= 0:   # already outside the range at the start
        return 0.0, limit
    return -k * math.log((limit - t_air) / (t_start - t_air)), limit


def box_temperature(t_min, t_air, t_start=COOLING_DEFAULTS["t_start"], k=COOLING_DEFAULTS["k"]):
    """T_box(t) = T_air + (T_start − T_air) · e^(−t / k)"""
    return t_air + (t_start - t_air) * math.exp(-t_min / k)
