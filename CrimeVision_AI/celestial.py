import math
from datetime import datetime, timezone
from typing import Any

ZODIAC_SIGNS = [
    ("Capricorn", "♑", (1, 19)),
    ("Aquarius", "♒", (2, 18)),
    ("Pisces", "♓", (3, 20)),
    ("Aries", "♈", (4, 19)),
    ("Taurus", "♉", (5, 20)),
    ("Gemini", "♊", (6, 20)),
    ("Cancer", "♋", (7, 22)),
    ("Leo", "♌", (8, 22)),
    ("Virgo", "♍", (9, 22)),
    ("Libra", "♎", (10, 22)),
    ("Scorpio", "♏", (11, 21)),
    ("Sagittarius", "♐", (12, 21)),
    ("Capricorn", "♑", (12, 31)),
]

WEEKDAY_RULERS = [
    ("Moon", "☽", "Intuition & Tides"),
    ("Mars", "♂", "Impulse & Conflict"),
    ("Mercury", "☿", "Signals & Messages"),
    ("Jupiter", "♃", "Expansion & Motive"),
    ("Venus", "♀", "Alliances & Value"),
    ("Saturn", "♄", "Structure & Time"),
    ("Sun", "☉", "Clarity & Visibility"),
]


def parse_timestamp_flexible(ts_str: str | None) -> datetime:
    if not ts_str:
        return datetime.now(timezone.utc)
    s = str(ts_str).strip()
    # Handle EXIF YYYY:MM:DD HH:MM:SS
    if len(s) >= 10 and s[4] == ":" and s[7] == ":":
        s = s[:4] + "-" + s[5:7] + "-" + s[8:]
    for candidate in (s.replace("Z", "+00:00"), s[:19], s[:10]):
        try:
            dt = datetime.fromisoformat(candidate)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except Exception:
            continue
    return datetime.now(timezone.utc)


def compute_celestial_context(ts_str: str | None = None) -> dict[str, Any]:
    """Compute real lunar phase, illumination, sun zodiac, planetary day ruler, and visibility window."""
    dt = parse_timestamp_flexible(ts_str)

    # Synodic month calculation referenced to known New Moon (2000-01-06 18:14 UTC)
    ref_new_moon = datetime(2000, 1, 6, 18, 14, tzinfo=timezone.utc)
    synodic_days = 29.53058867
    days_since = (dt - ref_new_moon).total_seconds() / 86400.0
    cycle_pos = (days_since % synodic_days) / synodic_days  # 0.0 .. 1.0
    lunar_age_days = round(cycle_pos * synodic_days, 1)
    illumination = round((1 - math.cos(2 * math.pi * cycle_pos)) * 50.0, 1)

    if cycle_pos < 0.03 or cycle_pos >= 0.97:
        phase_name, phase_icon = "New Moon", "🌑"
    elif cycle_pos < 0.22:
        phase_name, phase_icon = "Waxing Crescent", "🌒"
    elif cycle_pos < 0.28:
        phase_name, phase_icon = "First Quarter", "🌓"
    elif cycle_pos < 0.47:
        phase_name, phase_icon = "Waxing Gibbous", "🌔"
    elif cycle_pos < 0.53:
        phase_name, phase_icon = "Full Moon", "🌕"
    elif cycle_pos < 0.72:
        phase_name, phase_icon = "Waning Gibbous", "🌖"
    elif cycle_pos < 0.78:
        phase_name, phase_icon = "Last Quarter", "🌗"
    else:
        phase_name, phase_icon = "Waning Crescent", "🌘"

    # Tropical sun zodiac sign by month/day
    zodiac_name, zodiac_glyph = "Capricorn", "♑"
    m, d = dt.month, dt.day
    for sign, glyph, (end_m, end_d) in ZODIAC_SIGNS:
        if (m, d) <= (end_m, end_d):
            zodiac_name, zodiac_glyph = sign, glyph
            break

    # Approximate ecliptic longitude for wheel angle
    day_of_year = dt.timetuple().tm_yday
    sun_deg = round(((day_of_year - 80) % 365.25) / 365.25 * 360.0, 1)
    moon_deg = round((sun_deg + cycle_pos * 360.0) % 360.0, 1)

    ruler_name, ruler_glyph, ruler_theme = WEEKDAY_RULERS[dt.weekday()]

    hr = dt.hour
    if 6 <= hr < 17:
        vis_band = "Daylight Window (High ambient visibility)"
    elif 17 <= hr < 20 or 5 <= hr < 6:
        vis_band = "Twilight / Blue Hour (Rapid contrast shift)"
    else:
        vis_band = f"Nocturnal Window (Ambient lunar light ~{illumination}%)"

    return {
        "timestamp_iso": dt.isoformat(),
        "moon_phase": phase_name,
        "moon_icon": phase_icon,
        "lunar_age_days": lunar_age_days,
        "lunar_illumination_pct": illumination,
        "cycle_pos": round(cycle_pos, 4),
        "zodiac_sign": zodiac_name,
        "zodiac_glyph": zodiac_glyph,
        "sun_deg": sun_deg,
        "moon_deg": moon_deg,
        "planetary_ruler": f"{ruler_name} {ruler_glyph}",
        "ruler_theme": ruler_theme,
        "visibility_window": vis_band,
    }
