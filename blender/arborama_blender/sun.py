# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Tim Welch
"""Sun position and clear-sky light for any place, from a date and time. Pure Python (runs inside Blender too).

Position: the NOAA solar position algorithm (Meeus, "Astronomical Algorithms", as in NOAA's solar calculator): stated
accuracy about 0.01 degree for years 1950-2050, which is far below what a shadow or a render can show. Refraction is
NOAA's standard-atmosphere formula, so the elevation is the apparent one (the one shadows follow).

Grid north: the scene's frame is its CRS's grid, which differs from true north by the meridian convergence at
the scene (the manifest's grid_convergence_deg, computed with pyproj when the scene is built): a grid bearing is the
true bearing plus the convergence.

Light: clear-sky direct (DNI) and diffuse (DHI) irradiance from the Meinel air-mass model with the Laue altitude term
and a diffuse share from Liu-Jordan transmittance. These are textbook clear-sky estimates, not measurements, and are
labelled 'estimated' wherever they are used.
"""
import math
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

def parse_when(when, tz="UTC"):
    """'2026-12-21T14:00' (local time in tz unless an offset is given) or a datetime -> aware UTC datetime."""
    if isinstance(when, datetime):
        dt = when
    else:
        dt = datetime.fromisoformat(str(when).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        if ZoneInfo is None:
            raise RuntimeError("zoneinfo unavailable: give the time with an explicit UTC offset")
        dt = dt.replace(tzinfo=ZoneInfo(tz))
    return dt.astimezone(timezone.utc)


def julian_day(dt_utc):
    epoch = datetime(2000, 1, 1, 12, tzinfo=timezone.utc)
    return 2451545.0 + (dt_utc - epoch) / timedelta(days=1)


def solar_position(when, lat, lon, tz="UTC"):
    """Apparent solar position. Returns dict: azimuth_true (deg clockwise from true north), elevation (apparent, deg),
    elevation_geometric, zenith, declination, equation_of_time_min, utc (ISO)."""
    dt = parse_when(when, tz)
    jd = julian_day(dt)
    t = (jd - 2451545.0) / 36525.0
    l0 = (280.46646 + t * (36000.76983 + t * 0.0003032)) % 360.0
    m = 357.52911 + t * (35999.05029 - 0.0001537 * t)
    e = 0.016708634 - t * (0.000042037 + 0.0000001267 * t)
    mr = math.radians(m)
    c = (math.sin(mr) * (1.914602 - t * (0.004817 + 0.000014 * t))
         + math.sin(2 * mr) * (0.019993 - 0.000101 * t) + math.sin(3 * mr) * 0.000289)
    true_long = l0 + c
    omega = 125.04 - 1934.136 * t
    app_long = true_long - 0.00569 - 0.00478 * math.sin(math.radians(omega))
    eps0 = 23.0 + (26.0 + (21.448 - t * (46.815 + t * (0.00059 - t * 0.001813))) / 60.0) / 60.0
    eps = eps0 + 0.00256 * math.cos(math.radians(omega))
    decl = math.degrees(math.asin(math.sin(math.radians(eps)) * math.sin(math.radians(app_long))))
    y = math.tan(math.radians(eps / 2)) ** 2
    l0r = math.radians(l0)
    eot = 4 * math.degrees(y * math.sin(2 * l0r) - 2 * e * math.sin(mr) + 4 * e * y * math.sin(mr) * math.cos(2 * l0r)
                           - 0.5 * y * y * math.sin(4 * l0r) - 1.25 * e * e * math.sin(2 * mr))
    minutes = dt.hour * 60 + dt.minute + dt.second / 60 + dt.microsecond / 6e7
    tst = (minutes + eot + 4 * lon) % 1440.0
    ha = tst / 4 - 180.0 if tst / 4 >= 0 else tst / 4 + 180.0
    latr, decr, har = math.radians(lat), math.radians(decl), math.radians(ha)
    cosz = math.sin(latr) * math.sin(decr) + math.cos(latr) * math.cos(decr) * math.cos(har)
    zen = math.degrees(math.acos(max(-1.0, min(1.0, cosz))))
    el_geo = 90.0 - zen
    # azimuth clockwise from north
    az = math.degrees(math.atan2(math.sin(har), math.cos(har) * math.sin(latr) - math.tan(decr) * math.cos(latr))) + 180.0
    az %= 360.0
    el_app = el_geo + refraction(el_geo)
    return {"utc": dt.isoformat(), "azimuth_true": az, "elevation": el_app, "elevation_geometric": el_geo,
            "zenith": 90.0 - el_app, "declination": decl, "equation_of_time_min": eot, "hour_angle": ha}


def refraction(el):
    """NOAA's atmospheric refraction correction (degrees) for a geometric elevation el (degrees)."""
    if el > 85.0:
        return 0.0
    te = math.tan(math.radians(el))
    if el > 5.0:
        r = 58.1 / te - 0.07 / te ** 3 + 0.000086 / te ** 5
    elif el > -0.575:
        r = 1735.0 + el * (-518.2 + el * (103.4 + el * (-12.79 + el * 0.711)))
    else:
        r = -20.772 / te
    return r / 3600.0


def direction(az_grid, el):
    """Unit vector towards the sun in the local frame (x grid east, y grid north, z up)."""
    a, e = math.radians(az_grid), math.radians(el)
    return (math.sin(a) * math.cos(e), math.cos(a) * math.cos(e), math.sin(e))


def air_mass(el):
    """Kasten and Young (1989) relative optical air mass for an apparent elevation in degrees."""
    if el <= 0:
        return float("inf")
    return 1.0 / (math.sin(math.radians(el)) + 0.50572 * (el + 6.07995) ** -1.6364)


def clear_sky(el, altitude_m=0.0, doy=355):
    """Clear-sky irradiance estimate in W/m2: dni (normal to the sun), dhi (diffuse on a horizontal plane), ghi.

    DNI: Meinel (1976) with Laue's (1970) altitude term, scaled by the eccentricity of the Earth's orbit.
    DHI: Liu and Jordan (1960) clear-sky diffuse transmittance 0.271 - 0.294 * tau_b.
    Both are 'estimated' (textbook clear-sky models, no local measurement)."""
    if el <= 0:
        return {"dni": 0.0, "dhi": 0.0, "ghi": 0.0}
    i0 = 1361.0 * (1 + 0.033 * math.cos(2 * math.pi * doy / 365.0))
    am = air_mass(el)
    h = altitude_m / 1000.0
    tau_b = (1 - 0.14 * h) * 0.7 ** (am ** 0.678) + 0.14 * h
    dni = i0 * tau_b
    s = math.sin(math.radians(el))
    dhi = i0 * s * max(0.0, 0.271 - 0.294 * tau_b)
    return {"dni": dni, "dhi": dhi, "ghi": dni * s + dhi}


# Vertical optical depths at the three channels' central wavelengths (0.61, 0.55, 0.465 um, near Rec.709 / sRGB
# primaries): Rayleigh from Bodhaine et al. (1999) at sea level, aerosol Angstrom 0.1 at 0.55 um, exponent 1.3 (a clean
# maritime air mass; textbook values, not measured at the scene).
SUN_TAU_RGB = tuple(0.008569 * w ** -4 * (1 + 0.0113 * w ** -2 + 0.00013 * w ** -4) + 0.1 * (w / 0.55) ** -1.3
                    for w in (0.61, 0.55, 0.465))
SUN_COLOUR_REF_EL = 55.0      # white at 55 degrees (a typical sun for summer aerial photography)


def sun_colour(el, ref_el=SUN_COLOUR_REF_EL):
    """Linear RGB tint of direct sunlight at an apparent elevation, relative to the sun at ref_el (white there):
    exp(-tau_c * (m - m_ref)) per channel with the Kasten-Young air mass m, scaled to unit luminance (Rec.709) so the
    lamp's energy (from the clear-sky DNI) keeps its meaning. Low sun turns gold then orange (Rayleigh and haze take
    blue first). Estimated: textbook optical depths, a clear sky, no measurement."""
    if el <= 0.2:
        el = 0.2
    dm = air_mass(el) - air_mass(ref_el)
    c = [math.exp(-t * dm) for t in SUN_TAU_RGB]
    lum = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    return tuple(v / lum for v in c)


def sun_for(when, lat, lon, tz="UTC", convergence_deg=0.0, altitude_m=0.0):
    """Everything a scene needs from a date and time: position (true and grid), direction vector and clear-sky light.
    convergence_deg: grid bearing of true north at the scene (the manifest's grid_convergence_deg)."""
    p = solar_position(when, lat, lon, tz)
    az_grid = (p["azimuth_true"] + convergence_deg) % 360.0
    dt = parse_when(when, tz)
    doy = dt.timetuple().tm_yday
    light = clear_sky(p["elevation"], altitude_m=altitude_m, doy=doy)
    return {**p, "azimuth_grid": az_grid, "grid_convergence": convergence_deg,
            "direction_local": direction(az_grid, p["elevation"]), "clear_sky_w_m2": light, "evidence": {
                "position": "estimated",
                "position_basis": "NOAA/Meeus solar position for the given time (computed, about 0.01 degree)",
                "light": "estimated", "light_basis": "clear-sky models (Meinel/Laue DNI, Liu-Jordan DHI)"}}
