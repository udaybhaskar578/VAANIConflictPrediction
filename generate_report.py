"""Generate chart data and conflict windows for HTML report."""
import sys, json
sys.path.insert(0, "packages/ephemeris/src")
sys.path.insert(0, "packages/vedic-engine/src")
sys.path.insert(0, "packages/scoring/src")
sys.path.insert(0, "packages/mcp-server/src")

from datetime import date, datetime, time as dt_time
from types import SimpleNamespace

from ephemeris.swisseph_wrapper import SwissEphWrapper
from ephemeris.models import AyanamsaMode, SIGNS
from ephemeris.geocoder import Geocoder
from vedic_engine.parashari.models import NatalChart, SIGN_LORDS
from vedic_engine.parashari.dasha import VimshottariDasha
from vedic_engine.parashari.transits import TransitAnalyzer
from vedic_engine.parashari.synastry import SynastryAnalyzer
from vedic_engine.parashari.ashtakavarga import AshtakavargaCalculator
from vedic_engine.kp.placidus import PlacidusCalculator
from vedic_engine.kp.significators import KPSignificatorBuilder
from scoring.weights_loader import load_weights
from scoring.conflict_ranker import ConflictRanker
from scoring.models import KPConfirmation
from ephemeris.models import HouseCusp

wrapper = SwissEphWrapper()
geocoder = Geocoder()
weights = load_weights()

import argparse as _ap
_cli = _ap.ArgumentParser(description="VAANI Conflict Report Generator")
_cli.add_argument("--p1-name",  default="Person 1",  help="Person 1 name")
_cli.add_argument("--p1-dob",   required=True,        help="Person 1 DOB (YYYY-MM-DD)")
_cli.add_argument("--p1-time",  default="12:00",      help="Person 1 birth time (HH:MM)")
_cli.add_argument("--p1-loc",   required=True,        help="Person 1 birth location")
_cli.add_argument("--p2-name",  default="Person 2",  help="Person 2 name")
_cli.add_argument("--p2-dob",   required=True,        help="Person 2 DOB (YYYY-MM-DD)")
_cli.add_argument("--p2-time",  default="12:00",      help="Person 2 birth time (HH:MM)")
_cli.add_argument("--p2-loc",   required=True,        help="Person 2 birth location")
_cli.add_argument("--start",    required=True,        help="Analysis start date (YYYY-MM-DD)")
_cli.add_argument("--end",      required=True,        help="Analysis end date (YYYY-MM-DD)")
_args = _cli.parse_args()

PERSONS = [
    {"name": _args.p1_name, "dob": _args.p1_dob, "birth_time": _args.p1_time, "location": _args.p1_loc},
    {"name": _args.p2_name, "dob": _args.p2_dob, "birth_time": _args.p2_time, "location": _args.p2_loc},
]
START = date.fromisoformat(_args.start)
END   = date.fromisoformat(_args.end)

def build_whole_sign(anchor_sign, planets_dict):
    anchor_idx = SIGNS.index(anchor_sign)
    cusps = []
    for i in range(12):
        sign = SIGNS[(anchor_idx + i) % 12]
        lon  = ((anchor_idx + i) % 12) * 30.0
        cusps.append(HouseCusp(house=i+1, longitude=lon, sign=sign, degree_in_sign=0.0))
    return cusps

def build_natal(person):
    dob = date.fromisoformat(person["dob"])
    bt  = person["birth_time"]
    h, m = int(bt.split(":")[0]), int(bt.split(":")[1])
    bto = dt_time(h, m)
    dt  = datetime(dob.year, dob.month, dob.day, h, m)
    lat, lon = geocoder.geocode(person["location"])
    jd = wrapper.date_to_jd(dt)

    planets_list = wrapper.compute_planet_positions(jd, AyanamsaMode.LAHIRI)
    planets = {p.planet: p for p in planets_list}
    moon = planets["Moon"]; sun = planets["Sun"]
    moon_sign = moon.sign; sun_sign = sun.sign

    house_cusps = wrapper.compute_house_cusps(jd, lat, lon, AyanamsaMode.LAHIRI, system="W")
    asc_sign = house_cusps[0].sign if house_cusps else moon_sign

    sign_to_house, house_to_sign, planet_to_house, house_lord = {}, {}, {}, {}
    for c in house_cusps:
        sign_to_house[c.sign] = c.house
        house_to_sign[c.house] = c.sign
    for pname, pos in planets.items():
        h_val = sign_to_house.get(pos.sign)
        if h_val: planet_to_house[pname] = h_val
    for h_num, sgn in house_to_sign.items():
        house_lord[h_num] = SIGN_LORDS[sgn]

    import hashlib, uuid
    raw = f"{person['name']}|{person['dob']}|{person['birth_time']}|{person['location']}"
    chart_id = str(uuid.UUID(hashlib.md5(raw.encode()).hexdigest()))

    natal = NatalChart(
        chart_id=chart_id, name=person["name"], dob=dob,
        birth_time_provided=True, latitude=lat, longitude=lon,
        planets=planets, houses=house_cusps, ascendant_sign=asc_sign,
        moon_sign=moon_sign, sun_sign=sun_sign,
        sign_to_house=sign_to_house, planet_to_house=planet_to_house,
        house_to_sign=house_to_sign, house_lord=house_lord,
    )

    # KP chart
    ns = SimpleNamespace(chart_id=chart_id, name=person["name"])
    try:
        kp = PlacidusCalculator().compute_kp_chart(ns, jd, lat, lon, wrapper, True)
    except Exception:
        kp = None

    return natal, kp, lat, lon

def get_kp_confirmation(kp, natal):
    if kp is None:
        return KPConfirmation(confirmed=False, sublord_note="KP unavailable")
    sublord_7 = kp.cusp_sublords.get(7)
    if not sublord_7:
        return KPConfirmation(confirmed=False, sublord_note="7th sublord not found")
    try:
        builder = KPSignificatorBuilder()
        sigs = builder.build(kp, natal)
        conflict_planets = builder.get_conflict_significators(sigs, [6, 8, 12])
        confirmed = sublord_7 in conflict_planets
        houses_triggered = []
        if confirmed:
            for s in sigs:
                if s.planet == sublord_7:
                    houses_triggered = [h for h in s.houses_signified if h in [6,8,12]]
                    break
        note = (f"7th sublord {sublord_7} signifies {houses_triggered}" if confirmed
                else f"7th sublord {sublord_7} does not signify 6/8/12")
        return KPConfirmation(confirmed=confirmed, sublord_note=note)
    except Exception as e:
        return KPConfirmation(confirmed=False, sublord_note=str(e))

def get_dasha_today(natal):
    dasha = VimshottariDasha()
    moon = natal.planets.get("Moon")
    if not moon: return "Unknown", "Unknown"
    periods = dasha.get_dasha_periods(moon, natal.dob, date.today(), date.today())
    if periods: return periods[0].dasha_lord, periods[0].antardasha_lord
    return "Unknown", "Unknown"

print("Computing natal charts...")
natal1, kp1, lat1, lon1 = build_natal(PERSONS[0])
natal2, kp2, lat2, lon2 = build_natal(PERSONS[1])

print("Getting dasha info...")
dasha_lord1, antardasha_lord1 = get_dasha_today(natal1)
dasha_lord2, antardasha_lord2 = get_dasha_today(natal2)

print("Computing KP confirmations...")
kp_conf1 = get_kp_confirmation(kp1, natal1)
kp_conf2 = get_kp_confirmation(kp2, natal2)

print("Getting dasha periods for window...")
dasha = VimshottariDasha()
moon1 = natal1.planets.get("Moon")
moon2 = natal2.planets.get("Moon")
periods_1 = dasha.get_dasha_periods(moon1, natal1.dob, START, END) if moon1 else []
periods_2 = dasha.get_dasha_periods(moon2, natal2.dob, START, END) if moon2 else []

print("Computing transits...")
analyzer = TransitAnalyzer()
ashtaka = AshtakavargaCalculator()

def get_hits(natal, start, end):
    hits = analyzer.get_transit_hits(natal, start, end, wrapper)
    for hit in hits:
        try:
            bav, _ = ashtaka.get_bindus_for_transit(natal, hit.transiting_planet, hit.transit_house)
        except Exception:
            bav = 0
        hit.ashtakavarga_bindus = bav
    return hits

hits_1 = get_hits(natal1, START, END)
hits_2 = get_hits(natal2, START, END)

print("Computing synastry...")
synastry_report = SynastryAnalyzer().analyze(natal1, natal2)

print("Scoring conflict windows...")
ranker = ConflictRanker(weights)
conflict_windows, quiet_periods = ranker.rank(
    chart1=natal1, chart2=natal2,
    dasha_periods_1=periods_1, dasha_periods_2=periods_2,
    transit_hits_1=hits_1, transit_hits_2=hits_2,
    synastry_report=synastry_report,
    kp_confirmation_1=kp_conf1, kp_confirmation_2=kp_conf2,
    start_date=START, end_date=END,
)

# Build output dict
NAKSHATRA_SYMBOL = {
    "Ashwini":"♈","Bharani":"♈","Krittika":"♈",
    "Rohini":"♉","Mrigashira":"♉","Ardra":"♊",
    "Punarvasu":"♊","Pushya":"♋","Ashlesha":"♋",
    "Magha":"♌","Purva Phalguni":"♌","Uttara Phalguni":"♍",
    "Hasta":"♍","Chitra":"♎","Swati":"♎",
    "Vishakha":"♏","Anuradha":"♏","Jyeshtha":"♏",
    "Mula":"♐","Purva Ashadha":"♐","Uttara Ashadha":"♑",
    "Shravana":"♑","Dhanishta":"♑","Shatabhisha":"♒",
    "Purva Bhadrapada":"♒","Uttara Bhadrapada":"♓","Revati":"♓",
}

def planet_data(natal):
    result = {}
    for name, pos in natal.planets.items():
        result[name] = {
            "longitude": round(pos.longitude, 2),
            "sign": pos.sign,
            "degree": round(pos.degree_in_sign, 2),
            "nakshatra": pos.nakshatra,
            "pada": pos.nakshatra_pada,
            "retrograde": pos.retrograde,
            "house": natal.planet_to_house.get(name, 0),
        }
    return result

def natal_to_dict(natal, kp_conf, dasha_lord, antardasha_lord):
    return {
        "name": natal.name,
        "dob": natal.dob.isoformat(),
        "ascendant_sign": natal.ascendant_sign,
        "moon_sign": natal.moon_sign,
        "sun_sign": natal.sun_sign,
        "current_dasha_lord": dasha_lord,
        "current_antardasha_lord": antardasha_lord,
        "planets": planet_data(natal),
        "houses": {c.house: {"sign": c.sign, "longitude": round(c.longitude, 2)} for c in natal.houses},
        "house_lord": {str(k): v for k, v in natal.house_lord.items()},
        "kp_confirmed": kp_conf.confirmed,
        "kp_note": kp_conf.sublord_note,
    }

output = {
    "person1": natal_to_dict(natal1, kp_conf1, dasha_lord1, antardasha_lord1),
    "person2": natal_to_dict(natal2, kp_conf2, dasha_lord2, antardasha_lord2),
    "analysis_window": {"start": START.isoformat(), "end": END.isoformat()},
    "synastry": {
        "overall_tension": round(synastry_report.overall_synastry_tension, 2),
        "dominant_theme": synastry_report.dominant_theme,
        "tensions": [
            {
                "p1_planet": t.person_1_planet,
                "p2_point": t.person_2_point,
                "aspect": t.aspect,
                "orb": round(t.orb_degrees, 2),
                "score": round(t.tension_score, 2),
                "note": t.note,
            } for t in sorted(synastry_report.synastry_tensions, key=lambda x: -x.tension_score)[:6]
        ],
    },
    "conflict_windows": [
        {
            "start": w.start.isoformat(),
            "end": w.end.isoformat(),
            "peak_date": w.peak_date.isoformat(),
            "score": round(w.conflict_score, 2),
            "severity": w.severity,
            "signals": w.primary_signals[:4],
            "kp_confirmed": w.kp_confirmation.confirmed,
            "explanation": w.explanation,
        } for w in conflict_windows
    ],
    "quiet_periods": [
        {"start": q.start.isoformat(), "end": q.end.isoformat(), "note": q.note}
        for q in quiet_periods
    ],
}

with open("report_data.json", "w") as f:
    json.dump(output, f, indent=2)

print(f"\nDone.")
print(f"Conflict windows: {len(conflict_windows)}")
print(f"Quiet periods:    {len(quiet_periods)}")
print(f"Synastry tension: {synastry_report.overall_synastry_tension:.1f}")
print("Data saved to report_data.json")

# ── Generate HTML report from template ──────────────────────
import os, subprocess as _sub
_template_path = os.path.join(os.path.dirname(__file__), "report_template.html")
_output_path   = os.path.join(os.path.dirname(__file__), "report.html")

if os.path.exists(_template_path):
    with open(_template_path, encoding="utf-8") as _f:
        _tmpl = _f.read()
    _report_json = json.dumps(output, indent=2, ensure_ascii=False)
    _html = _tmpl.replace("%%REPORT_DATA%%", _report_json)
    with open(_output_path, "w", encoding="utf-8") as _f:
        _f.write(_html)
    print(f"HTML report saved to report.html")
    _sub.Popen(["open", _output_path])
else:
    print("Warning: report_template.html not found — skipping HTML generation")
