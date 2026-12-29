"""Motore: dati AMSAT/orbite/frequenze, orizzonte del terreno, passaggi, stima del segnale."""
import io
import json
import math
import os
import re
import socket
import ssl
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

import certifi
import numpy as np
from sgp4 import omm
from sgp4.api import Satrec, SatrecArray

from i18n import L, T

BASE = Path(__file__).resolve().parent
DATA = BASE / "data"


def user_dir():
    """Cartella scrivibile dell'utente: quella del programma non lo e' quando e' installato."""
    if sys.platform == "win32":
        root = Path(os.environ.get("LOCALAPPDATA", Path.home()))
    elif sys.platform == "darwin":
        root = Path.home() / "Library/Application Support"
    else:
        root = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    d = root / "in3aqk_sat"
    d.mkdir(parents=True, exist_ok=True)
    return d


USER = user_dir()
CACHE = USER / "cache"
CONFIG = USER / "config.json"
USER_TLE = CACHE / "tle_utente.txt"
UA = {"User-Agent": "SatPassPredictor/1.0"}
SSL_CTX = ssl.create_default_context(cafile=certifi.where())

URL_SUMMARY = "https://status.amsat.org/api/v1/summary.php?hours={}"
URL_CATALOG = "https://status.amsat.org/api/v1/catalog.php"
URL_GP_AMSAT = "https://newark192.amsat.org/gpdata/current/daily-bulletin.json"
URL_GP_CELESTRAK = "https://celestrak.org/NORAD/elements/gp.php?GROUP=amateur&FORMAT=json"
URL_GP_ONE = "https://celestrak.org/NORAD/elements/gp.php?CATNR={}&FORMAT=json"
URL_TLE_SATNOGS = "https://db.satnogs.org/api/tle/?format=json"
URL_OBS = ("https://network.satnogs.org/api/observations/?format=json&status=good&norad_cat_id={}"
           "&start={:%Y-%m-%dT%H:%M:%SZ}&end={:%Y-%m-%dT%H:%M:%SZ}")
URL_TX = "https://db.satnogs.org/api/transmitters/?format=json&status=active"
URL_NAMES = "https://db.satnogs.org/api/satellites/?format=json"
URL_DEM = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{}/{}/{}.png"

URL_PEAKS = "https://overpass-api.de/api/interpreter?data="

SECTORS = ["N", "NE", "E", "SE", "S", "SO", "O", "NO"]
AUTO, YES, NO = "auto", "ricevo", "non ricevo"

DEFAULTS = {
    "lang": "en",
    "peak_names": "it",         # nomi dei monti: it = italiani se esistono, local = quelli del posto
    "callsign": "IN3AQK",
    "locator": "JN56OO",
    "lat": 46.5848, "lon": 11.2027, "alt": 283.0,
    "ant_height": 8.0,          # m dal suolo
    "gain_v": 9.5, "gain_u": 12.0,  # dBi: Yagi classiche, 5 el. VHF + 8 el. UHF
    "beam_v": 0.0, "beam_u": 0.0,   # larghezza del lobo a -3 dB; 0 = stimata dal guadagno
    "rotor": "az",              # az, azel, fixed, omni: vedi ROTORS
    "tilt": 0.0,                # inclinazione delle antenne senza rotore di elevazione
    "el_max": 90.0,             # corsa del rotore di elevazione
    "fixed_az": 0.0,            # direzione delle antenne fisse
    "link": "uv",               # verso preferito: vedi LINKS
    "sectors": {n: AUTO for n in SECTORS},   # auto = decide il profilo dei monti
    "open_bonus": 5.0,          # gradi sotto il profilo dei monti accettati nei settori "ricevo"
    "blocked_el": 45.0,         # sotto questa quota i settori "non ricevo" sono chiusi
    "hours": 48, "days": 3,
    "min_heard": 10,            # ascolti confermati nel periodo per considerare attivo un satellite
    "lead_min": 10, "alert_stars": 2, "sounds": True, "utc": False,
    "tle_start": True,          # scarica TLE nuovi a ogni avvio, senza aspettare che la copia scada
    "tle_url": "",              # fonte TLE aggiuntiva, facoltativa
    "wol_name": "", "wol_mac": "", "wol_addr": "", "wol_host": "",   # PC da accendere via rete
    "satpc_dir": "", "pst_dir": "",          # cartelle di SatPC32 e PstRotator; vuoto = cercate da sole
    "satpc_on": True, "pst_on": True, "ext_groups": True,   # cosa aggiornare in quei programmi
}


# ---------------------------------------------------------------- configurazione
def load_config():
    cfg = json.loads(json.dumps(DEFAULTS))
    try:
        cfg.update(json.loads(CONFIG.read_text(encoding="utf8")))
    except (OSError, ValueError):
        pass
    return cfg


def save_config(cfg):
    CONFIG.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf8")


def locator_to_latlon(loc):
    """Centro del quadratino a 4 o 6 caratteri."""
    loc = loc.strip().upper()
    if not re.fullmatch(r"[A-R]{2}\d\d([A-X]{2})?", loc):
        raise ValueError(T("Locatore non valido"))
    v = [ord(c) - 65 if c.isalpha() else int(c) for c in loc]
    lon, lat = v[0] * 20 - 180 + v[2] * 2, v[1] * 10 - 90 + v[3]
    if len(v) == 6:
        return lat + (v[5] + .5) / 24, lon + (v[4] + .5) / 12
    return lat + .5, lon + 1.0


def latlon_to_locator(lat, lon):
    x, y = min(lon + 180, 359.99999), min(lat + 90, 179.99999)
    return (chr(65 + int(x // 20)) + chr(65 + int(y // 10)) + str(int(x % 20 // 2))
            + str(int(y % 10)) + chr(65 + int(x % 2 * 12)) + chr(65 + int(y % 1 * 24)))


# ---------------------------------------------------------------- rete e cache
def fetch(url, timeout=40):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA),
                                context=SSL_CTX, timeout=timeout) as r:
        return r.read()


def cached_json(name, url, max_age, warnings, force=False, min_age=300):
    """JSON da cache se recente, altrimenti dalla rete; se la rete manca usa la copia vecchia."""
    CACHE.mkdir(exist_ok=True)
    f = CACHE / name
    age = time.time() - f.stat().st_mtime if f.exists() else 1e12
    if age > max_age or (force and age > min_age):
        try:
            raw = fetch(url)
            d = json.loads(raw)
            f.write_bytes(raw)
            return d
        except (OSError, ValueError) as e:
            what = L(f"copia di {age / 3600:.0f} h fa", f"copy from {age / 3600:.0f} h ago") if f.exists() else T("dato mancante")
            warnings.append(f"{name}: {what} ({e})")
    return json.loads(f.read_text(encoding="utf8")) if f.exists() else None


# ---------------------------------------------------------------- satelliti
@dataclass(eq=False)
class Sat:
    norad: int
    name: str
    rec: Satrec = None
    epoch: float = 0.0
    modes: list = field(default_factory=list)   # dict: mode, heard, tlm, nothing, last, score
    tx: list = field(default_factory=list)      # frequenze del satellite
    alt: str = ""                               # altro nome con cui e' conosciuto

    @property
    def label(self):
        return f"{self.name} ({self.alt})" if self.alt else self.name

    @property
    def heard(self):
        """Ascolti confermati nei modi usabili; la sola telemetria non conta."""
        return sum(m["heard"] + m["signals"] for m in self.modes if m["usable"])

    @property
    def score(self):
        return max((m["score"] for m in self.modes if m["usable"]), default=0)


ISS = 25544
PRIORITY = ["ISS", "Lineare SSB", "Digitale", "FM", "Telemetria"]
MAX_ORBIT_AGE = 21 * 86400


def mode_priority(norad, mode):
    """0 ISS, 1 lineari SSB, 2 digitali e immagini, 3 FM, 4 sola telemetria."""
    m = mode.upper()
    if norad == ISS:
        return 0
    if "FM" in m:
        return 3
    if m == "NB" or re.fullmatch(r"[A-Z]/[A-Z]", m):
        return 1
    return 2 if re.search("DIGI|SSTV|SSDV|CODEC|FSK", m) else 4


def norm(s):
    s = re.sub(r"[^A-Z0-9]", "", s.upper())
    return re.sub(r"(?<=[A-Z])0+(?=\d)", "", s)


def aliases(*names):
    out = set()
    for n in names:
        for part in re.split(r"[()&]", n or ""):
            if norm(part):
                out.add(norm(part))
    return out


CALLSIGN = re.compile(r"(\d?[A-Z]{1,2}|[A-Z]\d)\d[A-Z]{1,4}")


def other_names(rows):
    """Funzione (norad, nome) -> altro nome del satellite, dall'elenco SatNOGS; "" se non ne ha."""
    by_id, by_name = {}, {}
    for r in rows or []:
        names = [n.strip() for n in [r.get("name") or "", *(r.get("names") or "").split(",")] if norm(n)]
        if r.get("norad_cat_id"):         # senza numero c'e' solo una voce segnaposto
            by_id[r["norad_cat_id"]] = names
        for n in names:
            by_name.setdefault(norm(n), names)

    def find(nid, name):
        names = by_id.get(nid) or by_name.get(norm(name)) or []
        return next((n for n in names if norm(n) != norm(name) and not CALLSIGN.fullmatch(n)), "")
    return find


def iso(s):
    d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()


def gp_to_rec(gp):
    g = {k: ("" if v is None else str(v)) for k, v in gp.items()}
    if "." not in g["EPOCH"]:
        g["EPOCH"] += ".0"
    rec = Satrec()
    omm.initialize(rec, g)
    return rec


def parse_tle(text):
    """Terzine o coppie TLE -> [(norad, epoca, rec, nome)]; scarta le righe con checksum errato."""
    def good(x):
        return len(x) >= 69 and x[68].isdigit() and int(x[68]) == sum(
            int(c) if c.isdigit() else c == "-" for c in x[:68]) % 10
    lines, out = [x.rstrip() for x in text.splitlines() if x.strip()], []
    for i, l1 in enumerate(lines[:-1]):
        l2 = lines[i + 1]
        if l1.startswith("1 ") and l2.startswith("2 ") and good(l1) and good(l2):
            rec = Satrec.twoline2rv(l1, l2)
            name = lines[i - 1].removeprefix("0 ") if i and lines[i - 1][:2] not in ("1 ", "2 ") else ""
            out.append((rec.satnum, (rec.jdsatepoch + rec.jdsatepochF - 2440587.5) * 86400, rec, name))
    return out


def load_orbits(catalog_ids, warnings, force=False, tle_url=""):
    """{norad: (epoca, rec, alias)}: per ogni satellite vince l'epoca piu' recente."""
    orbits = {}

    def add(nid, epoch, rec, names):
        old = orbits.get(nid)
        al = names | (old[2] if old else set())
        orbits[nid] = (epoch, rec, al) if not old or epoch > old[0] else (*old[:2], al)

    def add_gp(rows):
        for gp in rows or []:
            if not gp.get("NORAD_CAT_ID") or not gp.get("EPOCH"):
                continue
            try:
                add(int(gp["NORAD_CAT_ID"]), iso(gp["EPOCH"]), gp_to_rec(gp),
                    aliases(gp.get("AMSAT_NAME"), gp.get("OBJECT_NAME")))
            except (KeyError, ValueError):
                continue

    texts = [USER_TLE.read_text(encoding="utf8", errors="replace")] if USER_TLE.exists() else []
    if tle_url:
        try:
            texts.append(fetch(tle_url).decode(errors="replace"))
        except (OSError, ValueError) as e:
            warnings.append(L(f"TLE aggiuntivi: {e}", f"Extra TLEs: {e}"))
    for nid, epoch, rec, name in (x for t in texts for x in parse_tle(t)):
        add(nid, epoch, rec, aliases(name))
    add_gp(cached_json("gp_amsat.json", URL_GP_AMSAT, 6 * 3600, warnings, force))
    add_gp(cached_json("gp_celestrak.json", URL_GP_CELESTRAK, 6 * 3600, warnings, force, 7200))
    for nid in sorted(set(catalog_ids) - set(orbits)):
        add_gp(cached_json(f"gp_{nid}.json", URL_GP_ONE.format(nid), 12 * 3600, warnings, force, 7200))
    for t in cached_json("tle_satnogs.json", URL_TLE_SATNOGS, 12 * 3600, warnings, force, 7200) or []:
        nid = t.get("norad_cat_id")
        if not nid or nid in orbits:      # SatNOGS solo per cio' che manca altrove
            continue
        try:
            rec = Satrec.twoline2rv(t["tle1"], t["tle2"])
            add(nid, (rec.jdsatepoch + rec.jdsatepochF - 2440587.5) * 86400, rec,
                aliases(t["tle0"].removeprefix("0 ")))
        except (KeyError, ValueError, TypeError):
            continue
    return orbits


def band(hz):
    if not hz:
        return None
    m = hz / 1e6
    return "V" if 144 <= m <= 146 else "U" if 430 <= m <= 440 else "altro"


# in 144 si trasmette la terza armonica dentro i 435: molte stazioni si disturbano da sole la ricezione
LINKS = {"any": "Nessuna preferenza", "uv": "Prima uplink UHF, downlink VHF (U/v)",
         "vu": "Prima uplink VHF, downlink UHF (V/u)"}


def link(tx):
    """"uv" o "vu" per i modi in banda incrociata; "" per simplex, solo ascolto e altre bande."""
    pair = (band(tx["ul"][0]), band(tx["dl"][0])) if tx and tx["ul"] else None
    return {("U", "V"): "uv", ("V", "U"): "vu"}.get(pair, "")


def against(cfg, mode):
    """Verso contrario a quello preferito: vale un livello di qualita' in meno. La ISS e' esclusa dalla regola."""
    way = link(mode["tx"])
    return mode["prio"] != 0 and cfg["link"] != "any" and way not in ("", cfg["link"])


def rank(cfg, mode):
    """Ordine di importanza: ISS, verso preferito, poi SSB, digitali, FM."""
    pref = 0 if cfg["link"] in ("any", link(mode["tx"])) else 2 if against(cfg, mode) else 1
    return (0, 0, 0) if mode["prio"] == 0 else (1, pref, mode["prio"])


TONES = {27607: "67.0 Hz (attivazione 74.4 Hz)", 43678: "141.3 Hz", 25544: "67.0 Hz"}


HAM_MHZ = [(28, 29.7), (144, 146), (430, 440), (1240, 1300), (2300, 2450), (5650, 5850), (10450, 10500), (24000, 24250)]


def is_ham(hz):
    return bool(hz) and any(a <= hz / 1e6 <= b for a, b in HAM_MHZ)


def ham_tx(norad, all_tx):
    """Frequenze radioamatoriali attive; per la ISS anche equipaggio, EVA e Soyuz tra 118 e 450 MHz."""
    out = []
    for t in all_tx:
        if t["norad_cat_id"] != norad or not (
                is_ham(t["downlink_low"]) or norad == ISS and 118e6 <= (t["downlink_low"] or 0) <= 450e6):
            continue
        tone = re.search(r"(?:CTCSS|PL)\D{0,3}(\d+\.\d)", t["description"] or "")
        is_fm = (t["mode"] or "").startswith("FM") and t["uplink_low"]
        out.append({
            "desc": t["description"], "mode": t["mode"] or "", "type": t["type"],
            "dl": (t["downlink_low"], t["downlink_high"] or t["downlink_low"]),
            "ul": (t["uplink_low"], t["uplink_high"] or t["uplink_low"]) if t["uplink_low"] else None,
            "invert": bool(t["invert"]), "baud": t["baud"] or 0,
            "tone": TONES[norad] if is_fm and norad in TONES and "crew" not in t["description"] else (tone[1] + " Hz" if tone else ""),
        })
    return out


PSK_AUDIO = 1500      # Hz audio su cui centrare un beacon BPSK lento ricevuto in USB


def dial_offset(tx):
    """Di quanto sintonizzare sotto la frequenza pubblicata, che e' il centro del segnale: in USB resterebbe fuori dal filtro."""
    return PSK_AUDIO if "PSK" in tx["mode"].upper() and tx["baud"] <= 1200 and not tx["ul"] else 0


def beacon(sat, tx):
    """Beacon da ascoltare insieme al modo tx: stessa banda se c'e', poi CW, BPSK lento, altra telemetria. None se ignoto."""
    def order(t):
        m = t["mode"].upper()
        return band(t["dl"][0]) != band(tx["dl"][0]), 0 if m == "CW" else 1 if dial_offset(t) else 2
    return min((t for t in sat.tx if not t["ul"] and band(t["dl"][0]) in ("V", "U")
                and not re.match(r"SSTV|FM|AFSK|USB|LSB", t["mode"].upper())), key=order, default=None)


def tx_for_mode(mode, txs):
    """Frequenza piu' adatta al modo indicato da AMSAT; None se fuori da V/U."""
    m = mode.upper()
    if re.fullmatch(r"[UV]/A|.*(5\.8G|DVB|DATV|C/X).*|NB|WB", m):
        return None

    def rank(t):
        tm, d = t["mode"].upper(), (t["desc"] or "").upper()
        s = 0
        if "FM" in m or m == "CREW":
            s += 10 * (tm.startswith("FM") and t["ul"] is not None)
            s += 3 * (("CREW" in d) == (m == "CREW"))
        elif re.fullmatch(r"[UV]/[UV]", m):
            s += 10 * (t["type"] == "Transponder") + 2 * (tm in ("USB", "SSB"))
        elif "SSTV" in m or "SSDV" in m:
            key = "SSTV" if "SSTV" in m else "SSDV"
            s += 10 * (key in d or key in tm)
        elif "DIGI" in m:
            s += 5 * (t["ul"] is not None) + 3 * ("FSK" in tm)
            want = "V" if "VHF" in m else "U" if "UHF" in m else None
            s += 6 * (want == band(t["dl"][0]))
        else:
            s += 3 * (t["type"] == "Transmitter")
        return s
    best = max(txs, key=rank, default=None)
    return best


def iss_mode(tx):
    """Modo AMSAT corrispondente a una frequenza della ISS; None per telemetria e servizi."""
    d, m, mhz = (tx["desc"] or "").upper(), tx["mode"].upper(), tx["dl"][0] / 1e6
    if "SSTV" in m or "SSTV" in d:
        return "SSTV"
    if "APRS" in d:
        return "VHF Digi" if mhz < 200 else "UHF Digi"
    if m.startswith("FM"):
        return "FM" if "REPEATER" in d else "Crew" if "CREW" in d else None
    return None


def add_iss_signals(sat, days, warnings, force):
    """Affianca ad AMSAT le ricezioni SatNOGS: la ISS puo' essere attiva su un modo che nessuno ha segnalato."""
    now = datetime.now(timezone.utc)
    rows = cached_json(f"iss_satnogs_{days}.json", URL_OBS.format(ISS, now - timedelta(days=days), now), 1800,
                       warnings, force)
    if rows is None:
        return
    count = {}
    for r in rows:
        if r.get("norad_cat_id") == ISS and iso(r["start"]) > time.time() - days * 86400:
            count[r["transmitter_description"]] = count.get(r["transmitter_description"], 0) + 1
    for tx in sorted(sat.tx, key=lambda t: -count.get(t["desc"], 0)):
        n, name = count.get(tx["desc"], 0), iss_mode(tx)
        if not n or not name or band(tx["dl"][0]) not in ("V", "U"):
            continue
        mode = next((m for m in sat.modes if m["mode"] == name), None)
        if mode is None:
            mode = {"heard": 0, "tlm": 0, "nothing": 0, "last": "", "mode": name, "prio": 0, "score": 0, "signals": 0}
            sat.modes.append(mode)
        if not mode["signals"]:
            mode.update(tx=tx, usable=True)       # la frequenza piu' ricevuta per questo modo
        mode["signals"] += n


def load_satellites(cfg, warnings, force=False):
    hours = int(cfg["days"]) * 24
    summary = cached_json(f"amsat_summary_{hours}.json", URL_SUMMARY.format(hours), 900, warnings, force)
    catalog = cached_json("amsat_catalog.json", URL_CATALOG, 86400, warnings)
    if not summary or not catalog:
        raise RuntimeError(T("Dati AMSAT non disponibili: ") + "; ".join(warnings))
    ids = {c["name"]: c["norad_cat_id"] for c in catalog["data"]}
    reported = {s["name"] for s in summary["data"]}
    orbits = load_orbits({ids[n] for n in reported if ids.get(n)} | {ISS}, warnings, force, cfg["tle_url"])
    by_alias = {a: nid for nid, o in orbits.items() for a in o[2]}
    tx_all = cached_json("transmitters.json", URL_TX, 7 * 86400, warnings) or []
    other = other_names(cached_json("satellites.json", URL_NAMES, 7 * 86400, warnings))

    activity = {}
    if not any(n.startswith("ISS_") for n in reported):   # la ISS resta sempre in elenco
        activity["ISS_[FM]"] = {"heard": 0, "tlm": 0, "nothing": 0, "last": ""}
    for s in summary["data"]:
        a = activity.setdefault(s["name"], {"heard": 0, "tlm": 0, "nothing": 0, "last": ""})
        key = {"Telemetry Only": "tlm", "Not Heard": "nothing"}.get(s["report"], "heard")
        a[key] += s["report_count"]
        if key != "nothing":
            a["last"] = max(a["last"], s["latest_observation_time"] or "")

    sats, unmatched = {}, []
    for full, a in activity.items():
        m = re.match(r"(.+?)_\[(.+)\]$", full)
        base, mode = (m[1], m[2].replace("_", " ")) if m else (full, "")
        nid = ids.get(full) or by_alias.get(norm(base))
        if nid not in orbits or abs(time.time() - orbits[nid][0]) > MAX_ORBIT_AGE:
            nid = None                    # orbita mancante o troppo vecchia per essere attendibile
            unmatched.append(full)
        name = base.replace("_", " ")
        sat = sats.setdefault(nid or full, Sat(nid or 0, name, alt=other(nid or ids.get(full), name)))
        if nid and sat.rec is None:
            sat.epoch, sat.rec = orbits[nid][:2]
            sat.tx = ham_tx(nid, tx_all)
        tx = tx_for_mode(mode, [t for t in sat.tx if band(t["dl"][0]) in ("V", "U")])
        total = a["heard"] + a["tlm"] + a["nothing"]
        positive = a["heard"] + 0.4 * a["tlm"]
        a.update(mode=mode, signals=0, prio=mode_priority(nid, mode), tx=tx, usable=bool(tx and sat.rec),
                 score=round(positive * (a["heard"] + a["tlm"]) / total, 1) if total else 0)
        sat.modes.append(a)
    for s in sats.values():
        if s.norad == ISS:
            add_iss_signals(s, int(cfg["days"]), warnings, force)
        # modo principale: per priorita', ma solo tra quelli sentiti davvero e non per un caso isolato
        top = max((m["heard"] + m["signals"] for m in s.modes if m["usable"]), default=0)
        s.modes.sort(key=lambda a: (not a["usable"], a["heard"] + a["signals"] < max(1, top * .2), rank(cfg, a),
                                    -a["heard"] - a["signals"], -a["nothing"]))
    return sorted(sats.values(), key=lambda s: -max(m["score"] for m in s.modes)), unmatched


# ---------------------------------------------------------------- geometria
RE, F = 6378.137, 1 / 298.257223563


def gmst(jd):
    t = (jd - 2451545.0) / 36525
    s = 67310.54841 + (876600 * 3600 + 8640184.812866) * t + .093104 * t * t
    return np.radians(s % 86400 / 240)


def ecef(rec, ts):
    ts = np.atleast_1d(np.asarray(ts, float))
    jd = np.floor(ts / 86400) + 2440587.5
    fr = ts % 86400 / 86400
    err, r, _ = SatrecArray([rec]).sgp4(jd, fr)
    r = np.where(err[0][:, None] == 0, r[0], np.nan)
    g = gmst(jd + fr)
    c, s = np.cos(g), np.sin(g)
    return np.stack([c * r[:, 0] + s * r[:, 1], -s * r[:, 0] + c * r[:, 1], r[:, 2]], 1)


def look(rec, ts, lat, lon, alt_m):
    """Azimut, elevazione (gradi) e distanza (km)."""
    la, lo = math.radians(lat), math.radians(lon)
    e2 = F * (2 - F)
    n = RE / math.sqrt(1 - e2 * math.sin(la) ** 2)
    h = alt_m / 1000
    obs = np.array([(n + h) * math.cos(la) * math.cos(lo), (n + h) * math.cos(la) * math.sin(lo),
                    (n * (1 - e2) + h) * math.sin(la)])
    d = ecef(rec, ts) - obs
    e = -math.sin(lo) * d[:, 0] + math.cos(lo) * d[:, 1]
    nn = (-math.sin(la) * math.cos(lo) * d[:, 0] - math.sin(la) * math.sin(lo) * d[:, 1]
          + math.cos(la) * d[:, 2])
    u = (math.cos(la) * math.cos(lo) * d[:, 0] + math.cos(la) * math.sin(lo) * d[:, 1]
         + math.sin(la) * d[:, 2])
    rng = np.linalg.norm(d, axis=1)
    return np.degrees(np.arctan2(e, nn)) % 360, np.degrees(np.arcsin(u / rng)), rng


def subpoint(rec, ts):
    p = ecef(rec, ts)
    r = np.linalg.norm(p, axis=1)
    return (np.degrees(np.arcsin(p[:, 2] / r)), np.degrees(np.arctan2(p[:, 1], p[:, 0])), r - 6371.0)


def sun_position(ts):
    """Latitudine e longitudine del punto subsolare."""
    n = ts / 86400 + 2440587.5 - 2451545.0
    g = math.radians((357.528 + .9856003 * n) % 360)
    lam = math.radians((280.46 + .9856474 * n + 1.915 * math.sin(g) + .02 * math.sin(2 * g)) % 360)
    eps = math.radians(23.439)
    ra = math.atan2(math.cos(eps) * math.sin(lam), math.cos(lam))
    lon = math.degrees(ra - float(gmst(n + 2451545.0)))
    return math.degrees(math.asin(math.sin(eps) * math.sin(lam))), (lon + 180) % 360 - 180


def sunlit(rec, ts):
    la, lo = map(math.radians, sun_position(ts))
    s = np.array([math.cos(la) * math.cos(lo), math.cos(la) * math.sin(lo), math.sin(la)])
    p = ecef(rec, ts)[0]
    k = float(p @ s)
    return k > 0 or float(np.linalg.norm(p - k * s)) > 6371


# ---------------------------------------------------------------- orizzonte
def terrain_horizon(lat, lon, alt, progress=None):
    """Angolo delle montagne ogni 2 gradi di azimut, dal modello del terreno fino a 80 km."""
    from PIL import Image
    key = f"horizon_{lat:.4f}_{lon:.4f}_{alt:.0f}.json"
    f = CACHE / key
    if f.exists():
        return np.array(json.loads(f.read_text()))
    az = np.radians(np.arange(0, 360, 2))[:, None]
    d = np.geomspace(100, 80000, 500)[None, :]
    la = lat + np.degrees(d * np.cos(az) / 6371e3)
    lo = lon + np.degrees(d * np.sin(az) / (6371e3 * math.cos(math.radians(lat))))
    zoom = np.broadcast_to(np.where(d < 6000, 13, np.where(d < 25000, 11, 9)), la.shape)
    size = 256 * 2.0 ** zoom
    px = ((lo + 180) / 360 * size).astype(int)
    py = ((1 - np.arcsinh(np.tan(np.radians(la))) / math.pi) / 2 * size).astype(int)
    tiles = sorted(set(zip(zoom.ravel().tolist(), (px // 256).ravel().tolist(),
                           (py // 256).ravel().tolist())))
    if progress:
        progress(L(f"Profilo delle montagne: scarico {len(tiles)} riquadri…",
                   f"Mountain profile: downloading {len(tiles)} tiles…"))

    def get(t):
        a = np.asarray(Image.open(io.BytesIO(fetch(URL_DEM.format(*t)))).convert("RGB")).astype(float)
        return a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
    with ThreadPoolExecutor(8) as ex:
        grids = dict(zip(tiles, ex.map(get, tiles)))
    h = np.zeros(la.shape)
    for (z, x, y), g in grids.items():
        k = (zoom == z) & (px // 256 == x) & (py // 256 == y)
        h[k] = g[py[k] % 256, px[k] % 256]
    drop = d ** 2 / (2 * 6371e3 * 4 / 3)
    hor = np.maximum(np.degrees(np.arctan2(h - alt - drop, d)).max(axis=1), 0)
    CACHE.mkdir(exist_ok=True)
    f.write_text(json.dumps([round(float(v), 2) for v in hor]))
    return hor


def peaks(lat, lon):
    """Cime con nome e quota entro 50 km, da OpenStreetMap. Alla rete va solo la posizione arrotondata."""
    la, lo = round(lat, 1), round(lon, 1)
    f = CACHE / f"peaks_{la:.1f}_{lo:.1f}.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf8"))
    q = f"[out:json][timeout:60];node[natural=peak][name][ele](around:50000,{la:.1f},{lo:.1f});out;"
    d = json.loads(fetch(URL_PEAKS + urllib.parse.quote(q), 90))
    if d.get("remark"):                              # risposta interrotta dal server: non va conservata
        raise OSError(d["remark"])
    rows = []
    for e in d["elements"]:
        t = e["tags"]
        m = re.match(r"\d+(\.\d+)?", t["ele"])
        if m:
            local = re.split(r" - |\s*/\s*", t["name"])[0].strip()
            rows.append([e["lat"], e["lon"], float(m[0]), t.get("name:it", local), t.get("name:en", local)])
    CACHE.mkdir(exist_ok=True)
    f.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf8")
    return rows


def visible_peaks(cfg, terrain, rows):
    """(azimut, elevazione, quota, km, nome) delle cime che spuntano sul profilo, dalla piu' alta."""
    if not rows or not np.any(terrain):
        return []
    a = np.array([r[:3] for r in rows])
    dn = np.radians(a[:, 0] - cfg["lat"]) * 6371e3
    de = np.radians(a[:, 1] - cfg["lon"]) * 6371e3 * math.cos(math.radians(cfg["lat"]))
    d = np.maximum(np.hypot(dn, de), 1)
    az = np.degrees(np.arctan2(de, dn)) % 360
    el = np.degrees(np.arctan2(a[:, 2] - cfg["alt"] - cfg["ant_height"] - d ** 2 / (2 * 6371e3 * 4 / 3), d))
    ter = np.interp(az, np.arange(0, 362, 2), np.append(terrain, terrain[0]))
    out = [(float(az[i]), float(el[i]), float(a[i, 2]), float(d[i]) / 1000, rows[i][3 if cfg["peak_names"] == "it" else 4])
           for i in np.flatnonzero((el >= ter - 0.3) & (el > 1) & (d > 300))]
    return sorted(out, key=lambda x: -x[2])


def ground_elevation(lat, lon):
    d = json.loads(fetch(f"https://api.open-meteo.com/v1/elevation?latitude={lat:.5f}&longitude={lon:.5f}"))
    return float(d["elevation"][0])


def sector_of(az):
    return SECTORS[int((az + 22.5) % 360 // 45)]


def effective_horizon(cfg, terrain):
    """Terreno corretto con l'esperienza dell'operatore, un valore per grado."""
    az = np.arange(360)
    out = np.interp(az, np.arange(0, 362, 2), np.append(terrain, terrain[0]))
    for i in az:
        rule = cfg["sectors"].get(sector_of(i), AUTO)
        if rule == YES:
            out[i] = max(out[i] - cfg["open_bonus"], 0)
        elif rule == NO:
            out[i] = max(out[i], cfg["blocked_el"])
    return out


# ---------------------------------------------------------------- accensione del PC via rete
def parse_mac(text):
    h = re.sub(r"[\s:.\-]", "", text)
    if not re.fullmatch(r"[0-9A-Fa-f]{12}", h):
        raise ValueError(T("Indirizzo MAC non valido: servono 12 cifre esadecimali, per esempio 01:23:45:67:89:AB"))
    return bytes.fromhex(h)


def parse_addr(text, port=9):
    """"host" oppure "host:porta"; la porta normale del Wake-on-LAN e' 9."""
    m = re.fullmatch(r"([\w.\-]+)(?::(\d{1,5}))?", text.strip())
    if not m or not 0 < int(m[2] or port) < 65536:
        raise ValueError(T("Indirizzo di rete non valido"))
    return m[1], int(m[2] or port)


def remote_ready(host):
    """Il desktop remoto accetta connessioni: Windows e' avviato e pronto."""
    try:
        with socket.create_connection(parse_addr(host, 3389), 2):
            return True
    except (OSError, ValueError):
        return False


def wake(mac, addr=""):
    """Manda il "magic packet" a tutta la rete locale e, se indicato, anche a un indirizzo preciso."""
    packet = b"\xff" * 6 + parse_mac(mac) * 16
    targets = [("255.255.255.255", 9)] + ([parse_addr(addr)] if addr.strip() else [])
    sent, error = 0, None
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for t in targets:
            try:
                for _ in range(3):      # UDP non garantisce la consegna
                    s.sendto(packet, t)
                sent += 1
            except OSError as e:
                error = e
    if not sent or (error and addr.strip()):
        raise error


# ---------------------------------------------------------------- antenne
ROTORS = {"az": "Rotore solo in azimut", "azel": "Rotore in azimut ed elevazione",
          "fixed": "Direttiva fissa, senza rotore", "omni": "Omnidirezionale"}
# guadagni tipici in dBi: il valore resta modificabile
ANTENNAS = [("Verticale / ground plane", 2.0), ("Moxon / Yagi 2 el.", 6.0), ("Yagi 3 el.", 7.5), ("Yagi 4 el.", 8.5),
            ("Yagi 5 el.", 9.5), ("Yagi 6 el.", 10.5), ("Yagi 8 el.", 12.0), ("Yagi 10 el.", 13.0),
            ("Yagi 13 el.", 14.0), ("Yagi 16 el.", 15.5), ("Yagi 19 el.", 16.5)]


# ---------------------------------------------------------------- passaggi
MIN_SIGNAL = -12.0   # dB rispetto a un satellite a 2000 km al centro del lobo
STAR_TEXT = ["Non ricevibile", "Marginale", "Buono", "Ottimo"]


def beamwidth(gain_dbi):
    """Larghezza del lobo a -3 dB stimata dal guadagno."""
    return math.sqrt(29000 / 10 ** (gain_dbi / 10))


def beam(cfg, bnd):
    """Lobo a -3 dB della banda: quello impostato, altrimenti stimato dal guadagno."""
    k = "v" if bnd == "V" else "u"
    return cfg["beam_" + k] or beamwidth(cfg["gain_" + k])


def off_axis(cfg, az, el):
    """Gradi fra il satellite e il centro del lobo, secondo il tipo di puntamento."""
    if cfg["rotor"] == "omni":
        return np.zeros_like(el)
    if cfg["rotor"] == "azel":
        return np.maximum(el - cfg["el_max"], 0)
    if cfg["rotor"] == "fixed":
        e, t = np.radians(el), math.radians(cfg["tilt"])
        c = np.sin(e) * math.sin(t) + np.cos(e) * math.cos(t) * np.cos(np.radians(az - cfg["fixed_az"]))
        return np.degrees(np.arccos(np.clip(c, -1, 1)))
    return el - cfg["tilt"]


def signal(cfg, bnd, az, el, rng):
    """Livello relativo: guadagno perso fuori lobo (max 20 dB) piu' effetto della distanza."""
    key = "gain_v" if bnd == "V" else "gain_u"
    loss = np.minimum(12 * (off_axis(cfg, az, el) / beam(cfg, bnd)) ** 2, 20)
    return cfg[key] - DEFAULTS[key] - loss + 20 * np.log10(2000 / rng)


@dataclass(eq=False)
class Pass:
    sat: Sat
    t: np.ndarray
    az: np.ndarray
    el: np.ndarray
    rng: np.ndarray
    rate: np.ndarray     # km/s, positivo in allontanamento
    ok: np.ndarray       # sopra l'orizzonte effettivo e con segnale sufficiente
    sig: np.ndarray
    beam: np.ndarray     # dentro il lobo a -3 dB
    mode: dict
    stars: int = 0
    usable_s: float = 0
    beam_s: float = 0    # tempo utile dentro il lobo
    sun: bool = True
    beaten_by: object = None

    aos = property(lambda s: float(s.t[0]))
    los = property(lambda s: float(s.t[-1]))
    imax = property(lambda s: int(np.argmax(s.el)))
    tca = property(lambda s: float(s.t[s.imax]))

    @property
    def windows(self):
        """Intervalli utili come coppie di indici."""
        e = np.flatnonzero(np.diff(np.r_[0, self.ok.astype(int), 0]))
        out = []
        for a, b in zip(e[::2].tolist(), (e[1::2] - 1).tolist()):
            if out and a - out[-1][1] <= 6:       # unisce interruzioni fino a 30 s
                out[-1] = (out[-1][0], b)
            else:
                out.append((a, b))
        return [w for w in out if w[1] - w[0] >= 3]

    @property
    def stretches(self):
        """Intervalli utili divisi dove il satellite entra o esce dal lobo: (inizio, fine, nel lobo)."""
        out = []
        for a, b in self.windows:
            cut = [a] + [i for i in range(a + 1, b) if self.beam[i] != self.beam[i - 1]] + [b]
            out += [(i, j, bool(self.beam[i])) for i, j in zip(cut, cut[1:])]
        return out

    @property
    def end(self):
        """Fine dell'interesse: ultimo istante utile, o LOS se non ce n'e'."""
        return float(self.t[self.windows[-1][1]]) if self.windows else self.los

    @property
    def prio(self):
        return self.mode["prio"]


def active(cfg, sats):
    """Satelliti da seguire: sentiti abbastanza nel periodo. La ISS non si esclude mai."""
    return [s for s in sats if s.rec is not None and s.modes[0]["usable"]
            and (s.norad == ISS or s.heard >= max(cfg["min_heard"], 1))]


def find_passes(cfg, sats, terrain, start, hours):
    hor = effective_horizon(cfg, terrain)
    alt = cfg["alt"] + cfg["ant_height"]
    pos = (cfg["lat"], cfg["lon"], alt)
    grid = np.arange(start - 1800, start + hours * 3600, 30.0)
    out = []
    for sat in sats:
        if sat.rec is None or not sat.modes[0]["usable"]:
            continue
        mode = sat.modes[0]
        bnd = band(mode["tx"]["dl"][0])
        el = look(sat.rec, grid, *pos)[1]
        up = np.flatnonzero(np.diff(np.r_[0, (np.nan_to_num(el, nan=-90) > 0).astype(int), 0]))
        for a, b in zip(up[::2], up[1::2]):
            if a == 0 or b >= len(grid):    # passaggio tagliato dal bordo
                continue
            t = np.arange(grid[a - 1], grid[b] + 1, 5.0)
            az, e, rng = look(sat.rec, t, *pos)
            k = e >= 0
            if k.sum() < 12 or t[k][-1] < start:
                continue
            rate = np.gradient(rng, t)
            t, az, e, rng, rate = t[k], az[k], e[k], rng[k], rate[k]
            sig = signal(cfg, bnd, az, e, rng)
            ok = (e >= hor[az.astype(int) % 360]) & (sig >= MIN_SIGNAL)
            inside = off_axis(cfg, az, e) <= beam(cfg, bnd) / 2
            p = Pass(sat, t, az, e, rng, rate, ok, sig, inside, mode)
            p.usable_s, p.beam_s = float(ok.sum() * 5), float((ok & inside).sum() * 5)
            peak = sig[ok & inside].max(initial=-99)
            p.stars = (3 if p.beam_s >= 360 and peak > -5 else 2 if p.usable_s >= 180
                       else 1 if p.usable_s >= 60 else 0)
            if p.stars > 1 and against(cfg, mode):
                p.stars -= 1
            p.sun = sunlit(sat.rec, p.tca)
            out.append(p)
    out.sort(key=lambda p: p.aos)
    # a parita' di orario prevale la priorita', poi la qualita'; conta solo chi non e' gia' scartato
    kept = []
    for p in sorted((p for p in out if p.stars and p.windows), key=lambda p: (rank(cfg, p.mode), -p.stars, -p.sat.score, p.aos)):
        a, b = p.t[p.windows[0][0]], p.t[p.windows[-1][1]]
        p.beaten_by = next((q for q in kept if q.t[q.windows[0][0]] < b and q.t[q.windows[-1][1]] > a), None)
        if p.beaten_by is None:
            kept.append(p)
    return out


C_KMS = 299792.458


def doppler(hz, rate, uplink=False):
    """Frequenza da impostare in stazione."""
    return hz * (1 + rate / C_KMS) if uplink else hz * (1 - rate / C_KMS)


def iss_note(mode):
    """Da dove viene la conferma di attivita' della ISS."""
    if mode["heard"]:
        return ""
    if mode["signals"]:
        n = mode["signals"]
        return L(f"SatNOGS: {n} ricezioni, AMSAT: non sentita", f"SatNOGS: {n} receptions, AMSAT: not heard")
    return L("nessuna ricezione segnalata", "no reception reported")
