"""Physical constants, unit conversions, limits and default settings (all SI units)."""

# --- physics -------------------------------------------------------------
G = 9.80665                 # standard gravity, m/s²
R_AIR = 287.05              # specific gas constant of dry air, J/(kg·K)
RHO_SEA_LEVEL = 1.225       # standard air density, kg/m³
P_SEA_LEVEL = 101325.0      # standard pressure, Pa
KELVIN = 273.15
EARTH_RADIUS_KM = 6371.0

# barometric formula h = BARO_SCALE · (1 − (P / P0) ^ BARO_EXP)
BARO_SCALE = 44330.8        # m
BARO_EXP = 0.190263

WIND_POWER_LAW_ALPHA = 0.14  # wind profile exponent over open land


def g_to_ms2(value_g):
    return value_g * G


def ms2_to_g(value_ms2):
    return value_ms2 / G


# --- blood ---------------------------------------------------------------
HEMOLYSIS_LIMIT_EU = 0.8    # % at end of storage (Council of Europe)
HEMOLYSIS_LIMIT_FDA = 1.0   # % (US FDA)
BLOOD_T_MIN = 1.0           # °C, allowed transport range for red cells
BLOOD_T_MAX = 10.0

# --- default settings (every one can be changed in the forms) --------------
DRONE_DEFAULTS = {
    "airspeed": 15.0,        # m/s
    "max_wind": 10.0,        # m/s
    "max_gust": 12.0,        # m/s
    "min_temp": -10.0,       # °C
    "max_temp": 45.0,        # °C
    "max_rain": 0.0,         # mm/h
    "endurance": 30.0,       # min
    "reserve": 0.7,          # fraction of the endurance that may be used
    "flight_height": 120.0,  # m
}

DROP_DEFAULTS = {
    "height": 200.0,         # m
    "mass": 3.0,             # kg
    "box_cd": 1.05,
    "box_area": 0.3 * 0.2,   # m², largest face of a 0.3 × 0.2 × 0.2 m box
    "diameter": 1.2,         # m, parachute
    "parachute_cd": 1.5,
    "t_open": 7.0,           # s after release
    "t_fill": 0.1,           # s for the parachute to fill
    "stop_distance": 0.03,   # m, packaging and ground give at impact
    "rho": RHO_SEA_LEVEL,    # kg/m³
}

COOLING_DEFAULTS = {
    "t_start": 4.0,          # °C, blood when packed
    "k": 60.0,               # min, time constant of the box
}

# --- flight analysis ------------------------------------------------------
FLIGHT_DEFAULTS = {
    "mass": 3.0,             # kg payload
    "threshold_g": 2.0,      # event threshold
    "merge_s": 0.05,         # crossings closer than this are one event
    "pad_s": 0.02,           # window padding before/after an event
    "pulse_gap_s": 0.005,    # inside an event, dips below the threshold longer than this split it into pulses
    "rebound_window_s": 0.5, # pulses/events up to this long after the impact peak are rebounds
    "quiet_s": 0.5,          # quiet period before the event for offset removal
    "p0_window_s": 10.0,     # last seconds of the recording used as ground pressure
    "speed_window_s": 1.0,   # sliding fit window for vertical speed
    "cutoff_hz": None,       # optional low-pass filter (None = off)
    "crosscheck_limit": 0.30,
}

CALIBRATED_RANGE_FACTOR = 2.0   # impact speed above 2 × measured descent speed is outside the model's range
