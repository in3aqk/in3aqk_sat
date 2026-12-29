"""Aggiorna SatPC32 e PstRotator: orbite, gruppi dei satelliti attivi e frequenze mancanti."""
import csv
import io
import math
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import core
from i18n import L

GROUPS = ["Standard", "ISS", "FM Repeaters", "Linear", "APRS", "SSTV", "Digital", "Telemetria"]
PST_GROUPS = {1: ["Linear"], 2: ["APRS", "Digital", "Telemetria"], 3: ["FM Repeaters"], 4: ["SSTV"]}
MAX_SATS = MAX_GROUPS = 12        # limiti di SatPC32
DAYS = 30                         # periodo di attivita' AMSAT per formare i gruppi
STATION = core.DATA / "station"    # liste di IN3AQK, vedi packaging/lists.py
KEPS, TLES = "radio.csv", "radio.txt"
HEADER = ("OBJECT_NAME,OBJECT_ID,EPOCH,MEAN_MOTION,ECCENTRICITY,INCLINATION,RA_OF_ASC_NODE,ARG_OF_PERICENTER,"
          "MEAN_ANOMALY,EPHEMERIS_TYPE,CLASSIFICATION_TYPE,NORAD_CAT_ID,ELEMENT_SET_NO,REV_AT_EPOCH,BSTAR,"
          "MEAN_MOTION_DOT,MEAN_MOTION_DDOT")
ALPHA5 = "ABCDEFGHJKLMNPQRSTUVWXYZ"


# ---------------------------------------------------------------- programmi installati
def is_satpc(d):
    return (d / "SatFiles.SQF").is_file() and (d / "Doppler.SQF").is_file()


def is_pst(d):
    return (d / "PstRotator.exe").is_file()


def find(cfg):
    """(cartella dati di SatPC32, cartella di PstRotator); None per chi non c'e'."""
    def first(own, places, good):
        return next((d for d in [Path(own)] * bool(own) + places if good(d)), None)
    env = os.environ
    pf = [Path(env[k]) / "PstRotator" for k in ("ProgramFiles(x86)", "ProgramFiles") if env.get(k)]
    data = [Path(env["APPDATA"]) / "SatPC32"] if env.get("APPDATA") else []
    return first(cfg["satpc_dir"], data, is_satpc), first(cfg["pst_dir"], pf, is_pst)


def running():
    """Nomi in minuscolo dei processi attivi."""
    if sys.platform != "win32":
        return {""}
    out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace",
                         creationflags=subprocess.CREATE_NO_WINDOW, timeout=30).stdout
    return {r[0].lower() for r in csv.reader(io.StringIO(out)) if r}


def opened(titles):
    """Quali dei programmi indicati sono aperti; errore se non si riesce a saperlo."""
    try:
        procs = running()
    except (OSError, subprocess.SubprocessError):
        procs = set()
    if not procs:
        raise RuntimeError(L("non riesco a verificare se i programmi sono chiusi, non modifico nulla",
                             "cannot check whether the programs are closed, nothing changed"))
    return [t for t in titles if any(p.startswith(t.lower()) for p in procs)]


# ---------------------------------------------------------------- file
def read(p):
    return p.read_bytes().decode("latin1").replace("\r\n", "\n") if p.is_file() else ""


class Writer:
    """Scrive solo i file cambiati, dopo averne salvato una copia."""
    def __init__(self, root):
        self.root, self.dir, self.changed = root, root / time.strftime("%Y-%m-%d_%H%M%S"), []

    def write(self, p, text):
        raw = text.replace("\n", "\r\n").encode("latin1", "replace")
        if p.is_file():
            if p.read_bytes() == raw:
                return
            keep = self.dir / p.parent.name / p.name
            keep.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, keep)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_bytes(raw)
        os.replace(tmp, p)
        self.changed.append(p)

    def prune(self, keep=10):
        for d in sorted(x for x in self.root.glob("*") if x.is_dir())[:-keep]:
            shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------- orbite
def elements(rec):
    """Elementi medi nelle unita' di CSV e TLE."""
    rev = 1440 / (2 * math.pi)                    # rad/min -> giri/giorno
    t = datetime(1970, 1, 1) + timedelta(days=rec.jdsatepoch - 2440587.5) + timedelta(days=rec.jdsatepochF)
    return {"epoch": t, "n": rec.no_kozai * rev, "e": rec.ecco, "ndot": rec.ndot * rev * 1440,
            "nddot": rec.nddot * rev * 1440 ** 2, "bstar": rec.bstar,
            **{k: math.degrees(getattr(rec, a)) % 360
               for k, a in (("i", "inclo"), ("node", "nodeo"), ("peri", "argpo"), ("m", "mo"))}}


def designator(rec):
    d = (rec.intldesg or "").strip()
    return d if re.fullmatch(r"\d{5}[A-Z]{1,3}", d) else ""


def csv_row(name, nid, rec):
    x, d = elements(rec), designator(rec)
    full = f"{'19' if d[:2] >= '57' else '20'}{d[:2]}-{d[2:]}" if d else ""
    return ",".join([name, full, x["epoch"].isoformat(timespec="microseconds"), f"{x['n']:.8f}", f"{x['e']:.8f}",
                     *(f"{x[k]:.4f}" for k in ("i", "node", "peri", "m")), "0", "U", str(nid), "999",
                     str(rec.revnum), f"{x['bstar']:.10f}", f"{x['ndot']:.8f}", f"{x['nddot']:.10f}"])


def exponent(v):
    """Notazione TLE: 0.00026762 -> ' 26762-3'."""
    if abs(v) < 1e-10:
        return " 00000-0"
    m, e = f"{abs(v):.4e}".split("e")
    return f"{'-' if v < 0 else ' '}{m.replace('.', '')}{'+' if int(e) >= 0 else '-'}{abs(int(e) + 1)}"


def tle(name, nid, rec):
    """Tre righe TLE; i numeri di catalogo oltre 99999 diventano Alpha-5 (100470 -> A0470)."""
    x = elements(rec)
    num = f"{nid:05d}" if nid < 100000 else f"{ALPHA5[nid // 10000 - 10]}{nid % 10000:04d}"
    day = (x["epoch"] - datetime(x["epoch"].year, 1, 1)) / timedelta(days=1) + 1
    dot = f"{'-' if x['ndot'] < 0 else ' '}{abs(x['ndot']):.8f}".replace("0.", ".", 1)
    l1 = (f"1 {num}U {designator(rec):<8} {x['epoch']:%y}{day:012.8f} {dot} {exponent(x['nddot'])} "
          f"{exponent(x['bstar'])} 0  999")
    l2 = (f"2 {num} {x['i']:8.4f} {x['node']:8.4f} {round(x['e'] * 1e7):07d} {x['peri']:8.4f} {x['m']:8.4f} "
          f"{x['n']:11.8f}{rec.revnum % 100000:5d}")
    out = [f"{name:<24}"]
    for s in (l1, l2):
        if len(s) != 68:
            raise ValueError(f"TLE {name}: {len(s)}")
        out.append(s + str(sum(int(c) if c.isdigit() else c == "-" for c in s) % 10))
    return "\n".join(out)


# ---------------------------------------------------------------- nomi, frequenze, gruppi
def amsat_names(text):
    """{norad: nome} da AmsatNames.txt."""
    rows = (re.match(r"(\d+)\s+\S+\s+(.+?)\s*$", x) for x in text.splitlines())
    return {int(m[1]): m[2] for m in rows if m}


def name_line(nid, rec, name):
    return f"{nid:05d} {designator(rec) or '00000A'}".ljust(15) + name     # il nome deve iniziare a colonna 16


def frequencies(text):
    """{nome: [campi]} da un file Doppler.sqf."""
    out = {}
    for x in text.splitlines():
        f = [c.strip() for c in x.split(",")]
        if not x.startswith(";") and len(f) >= 6:
            out.setdefault(f[0], []).append(f)
    return out


def doppler_lines(name, txs):
    """Righe Doppler.sqf per un satellite che ne e' privo."""
    out = []
    order = sorted(txs, key=lambda t: (not t["ul"], t["mode"] in ("CW", "BPSK")))
    for t in order:
        if core.band(t["dl"][0]) not in ("V", "U"):
            continue
        m = t["mode"].upper()
        dl, ul = (f"{(sum(p) / 2 - x) / 1000:.4f}".rstrip("0").rstrip(".") if p else "0"
                  for p, x in ((t["dl"], core.dial_offset(t)), (t["ul"], 0)))
        rx = m if m in ("FM", "FMN", "CW", "USB", "LSB") else "USB" if "PSK" in m else "FM"
        inv = t["invert"] and ul != "0"
        up = {"USB": "LSB", "LSB": "USB"}.get(rx, rx) if inv else rx
        note = re.sub(r"[,;]", " ", t["desc"] or "")[:60].strip()
        rows = [f"{name},{dl},{ul},{rx},{up},{'REV' if inv else 'NOR'},0,0,{note}"]
        if ul != "0" and core.band(t["dl"][0]) == core.band(t["ul"][0]):    # in modo satellite serve la salita a zero
            rows.insert(0, f"{name},{dl},0,{rx},{rx},NOR,0,0,solo ascolto {note}")
        out += [r for r in rows if r not in out]
    return out


def same_mode(row, other):
    """Due righe Doppler.sqf che sintonizzano la radio allo stesso modo; tollera le calibrazioni a mano."""
    def key(f):
        m = f[3].upper()
        return "FM" if m.startswith("FM") else "SSB" if m in ("USB", "LSB") else m
    (dl, ul), (dl2, ul2) = ((float(v or 0) for v in f[1:3]) for f in (row, other))
    near = 30 if row[5].upper() == "REV" else 3          # kHz: di un transponder conta la banda, non il centro
    return key(row) == key(other) and bool(ul) == bool(ul2) and abs(dl - dl2) <= near and abs(ul - ul2) <= near


def add_modes(text, sats, names):
    """Per ogni satellite tutti i modi noti: prima la fonia, poi il beacon, poi telemetrie e il resto.
    Le righe esistenti possono cambiare posto ma non contenuto."""
    lines = text.split("\n")
    split = lambda x: [c.strip() for c in x.split(",")]
    for s in sats:
        at = [i for i, x in enumerate(lines) if split(x)[0] == names[s.norad] and len(split(x)) >= 6]
        if not at:
            continue
        rows = [lines[i] for i in at]
        voice = [split(r) for t in s.tx if t["ul"] and t["mode"].upper() in ("FM", "FMN", "USB", "LSB", "SSB")
                 and not re.search(r"APRS|DIGI", (t["desc"] or "").upper()) for r in doppler_lines("", [t])]
        b = core.beacon(s, next((m["tx"] for m in s.modes if m["tx"]), None) or s.tx[0])
        beacon = [split(r) for r in doppler_lines("", [b])] if b else []
        for t in ([b] if b else []) + [t for t in s.tx if t is not b]:
            desc = t["desc"] or t["mode"]
            if t is b and "beacon" not in desc.lower():
                desc = f"Beacon {desc}"
            rows += [r for r in doppler_lines(names[s.norad], [{**t, "desc": desc}])
                     if not any(same_mode(split(r), split(x)) for x in rows)]

        def order(r):
            f = split(r)
            if float(f[2] or 0) and any(same_mode(f, v) for v in voice):
                return 0
            return 1 if any(same_mode(f, x) for x in beacon) else 2
        rows.sort(key=order)
        for i, r in zip(at, rows):
            lines[i] = r
        lines[at[-1] + 1:at[-1] + 1] = rows[len(at):]
    return "\n".join(lines)


def add_frequencies(text, sats, names):
    """Aggiunge i satelliti mancanti; le righe esistenti, magari calibrate a mano, non si toccano."""
    have = frequencies(text)
    new = [r for s in sats if names[s.norad] not in have for r in doppler_lines(names[s.norad], s.tx)]
    if not new:
        return text
    lines = text.rstrip("\n").split("\n")
    at = max((i for i, x in enumerate(lines) if x and not x.startswith(";")), default=len(lines) - 1) + 1
    return "\n".join(lines[:at] + new + lines[at:]) + "\n"


def activity(s):
    return sum(m["heard"] + .4 * m["tlm"] for m in s.modes)


def make_groups(sats):
    """{gruppo: [Sat]} con i satelliti che hanno dato segni di vita, dal piu' sentito."""
    groups = {g: [] for g in GROUPS}
    for s in sorted(sats, key=lambda s: (-activity(s), s.name)):
        iss = s.norad == core.ISS
        if s.rec is None or s.rec.no_kozai * 1440 / (2 * math.pi) < 2 or not s.tx or not (iss or activity(s)):
            continue                              # senza orbita, geostazionario, fuori dalle bande o muto
        modes = " ".join(m["mode"].upper() for m in s.modes if iss or m["heard"] + m["tlm"])
        kinds = [g for g, rule in (("FM Repeaters", r"\bFM\b"), ("Linear", r"(?<!\S)[HAVUL]/[HAVUL](?!\s+(FM|DIGI))(?!\S)"),
                                   ("SSTV", r"\bSSTV\b"), ("Digital", r"\bDIGI\b|CODEC|\bFSK\b")) if re.search(rule, modes)]
        if any(t["ul"] and t["baud"] == 1200 and t["dl"] == t["ul"] and 145.8e6 <= t["dl"][0] <= 146e6 for t in s.tx):
            kinds.append("APRS")
        for g in ["Standard", *(["ISS"] if iss else []), *(kinds or ["Telemetria"])]:
            groups[g].append(s)
    for g, x in groups.items():
        if g != "Standard":
            x.sort(key=lambda s: s.norad != core.ISS)
        del x[MAX_SATS:]
    return {g: x for g, x in groups.items() if x}


def pst_block(name, rows, kind):
    """Scheda di un satellite nei preferiti di PstRotator, con la frequenza adatta al gruppo."""
    def fits(f):
        note = " ".join(f[8:]).upper()
        return {"Linear": f[5].upper() == "REV", "SSTV": "SSTV" in note, "APRS": "APRS" in note}.get(kind, True)
    f = next((f for f in rows if fits(f)), rows[0])
    dl, ul = (round(float(v or 0) * 1000) for v in f[1:3])
    way = "Not linked" if not ul else "Reverse" if f[5].upper() == "REV" else "Normal"
    return f"[{name}]\nDownLink={dl}\nUpLink={ul}\nRxMode={f[3]}\nTxMode={f[4] or f[3]}\nLinkage={way}\n"


def pst_favorites(text):
    """{nome: scheda} da un file SatellitesN.txt."""
    parts = re.split(r"(?m)^(?=\[)", text)
    return {p[1:p.index("]")]: p.rstrip("\n") + "\n" for p in parts if p.startswith("[") and "]" in p}


# ---------------------------------------------------------------- aggiornamento
def group_list(d):
    text = read(d / "SatFiles.SQF")
    return [x.strip() for x in text.split(";")[0].splitlines() if x.strip()]


def members(d, suffix, names):
    return [x.strip() for g in names for x in read(d / f"{g}.{suffix}").splitlines() if x.strip() not in ("", "+", "-", "\0")]


def write_groups(out, d, groups):
    """Elenco dei gruppi di SatPC32; quelli creati dall'utente restano, ognuno col suo file di orbite."""
    src = read(d / "SatSources.SQF").splitlines()
    other = [(g, src[i] if i < len(src) else "") for i, g in enumerate(group_list(d))
             if g.lower() not in {x.lower() for x in GROUPS}]
    here = str(d / "Kepler" / KEPS)
    every = ([(g, here) for g in groups] + [(g, s or here) for g, s in other])[:MAX_GROUPS]
    old = read(d / "SatFiles.SQF")
    tail = old[old.index(";"):] if ";" in old else ""
    out.write(d / "SatFiles.SQF", "\n".join(g for g, _ in every) + "\n" + tail)
    out.write(d / "SatSources.SQF", "\n".join([s for _, s in every] + [here] * (MAX_GROUPS - len(every))) + "\n")


def install_lists(out, satpc, pst):
    """Mette nei programmi le liste di IN3AQK distribuite con l'app."""
    for title, d in (("SatPC32", satpc), ("PstRotator", pst)):
        for p in sorted((STATION / title).iterdir()) if d else ():
            if p.name != "SatFiles.SQF":
                out.write(d / p.name, read(p))
    if satpc:
        write_groups(out, satpc, group_list(STATION / "SatPC32"))


def update(cfg, satpc, pst, groups, status=lambda _: None, install=False):
    """Aggiorna i programmi indicati (cartella o None). Restituisce (messaggi, avvisi).
    Con install mette prima le liste di IN3AQK e poi solo le orbite."""
    groups = groups and not install
    warn, notes = [], []

    def check():
        busy = opened([t for t, d in (("SatPC32", satpc), ("PstRotator", pst)) if d])
        if busy:
            raise RuntimeError(L(f"{' e '.join(busy)}: programma aperto, non modifico nulla. Chiudilo e ripeti.",
                                 f"{' and '.join(busy)}: program running, nothing changed. Close it and repeat."))
    check()
    status(L("Scarico orbite e attività…", "Downloading orbits and activity…"))
    sats, _ = core.load_satellites({**cfg, "days": DAYS}, warn, True)
    sats = [s for s in sats if s.rec is not None]
    if len(sats) < 5:
        raise RuntimeError(L("troppo poche orbite valide, non modifico nulla", "too few valid orbits, nothing changed"))
    out = Writer(core.USER / "backup")
    if install:
        check()
        install_lists(out, satpc, pst)
    known = amsat_names(read(satpc / "AmsatNames.txt")) if satpc else {}
    names = {s.norad: known.get(s.norad, s.name) for s in sats}
    rows = {s.norad: (names[s.norad], s.rec) for s in sats}

    # i satelliti gia' scelti dall'utente restano aggiornati anche se nessuno li segnala
    used = set()
    if satpc:
        iss = [x.strip() for x in read(satpc / "ISSFiles.SQF").split(";")[0].splitlines() if x.strip()]
        used |= set(members(satpc, "Sat", group_list(satpc))) | set(members(satpc, "ISS", iss))
    if pst:
        used |= {n for i in PST_GROUPS for n in pst_favorites(read(pst / f"Satellites{i}.txt"))}
    lost = used - set(names.values())
    if lost:
        orbits = core.load_orbits(set(), warn, False, cfg["tle_url"])
        alias = {a: nid for nid, o in orbits.items() for a in o[2]} | {core.norm(n): nid for nid, n in known.items()}
        for n in sorted(lost):
            nid = alias.get(core.norm(n))
            if nid in orbits and nid not in rows and abs(time.time() - orbits[nid][0]) < core.MAX_ORBIT_AGE:
                rows[nid] = (n, orbits[nid][1])
    warn[:] = [w for w in warn if not w.startswith("gp_")]      # singoli satelliti senza orbita: non riguardano i gruppi
    rows = dict(sorted(rows.items()))
    active = make_groups(sats)
    chosen = list({s.norad: s for g in active.values() for s in g}.values())

    def job(title, folder, orbits, lists):
        if not folder:
            return
        status(L(f"Aggiorno {title}…", f"Updating {title}…"))
        try:
            orbits(folder)
            msg = L(f"{title}: {len(rows)} orbite", f"{title}: {len(rows)} orbits")
            if groups:
                lists(folder)
                msg += L(", gruppi e frequenze", ", groups and frequencies")
            if install:
                msg += L(", liste IN3AQK installate", ", IN3AQK lists installed")
            notes.append(msg)
        except PermissionError as e:
            warn.append(L(f"{title}: scrittura non permessa ({e.filename})", f"{title}: writing not allowed ({e.filename})"))

    def satpc_orbits(d):
        (d / "Kepler").mkdir(exist_ok=True)
        out.write(d / "Kepler" / KEPS, "\n".join([HEADER, *(csv_row(n, i, r) for i, (n, r) in rows.items())]) + "\n")
        if not groups and KEPS not in read(d / "SatSources.SQF"):
            warn.append(L(f"SatPC32: scegli {KEPS} nel menu Satellites, oppure aggiorna anche i gruppi",
                          f"SatPC32: choose {KEPS} in the Satellites menu, or update the groups too"))

    def satpc_lists(d):
        text = read(d / "AmsatNames.txt")
        new = [name_line(s.norad, s.rec, names[s.norad]) for s in chosen if s.norad not in known]
        if new:
            out.write(d / "AmsatNames.txt", (text.rstrip("\n") + "\n" if text else "") + "\n".join(new) + "\n")
        text = add_frequencies(read(d / "Doppler.SQF"), chosen, names)
        out.write(d / "Doppler.SQF", add_modes(text, chosen, names))
        for g, x in active.items():
            out.write(d / f"{g}.Sat", "".join(f"{names[s.norad]}\n+\n" for s in x))
        write_groups(out, d, active)

    def pst_orbits(d):
        out.write(d / TLES, "\n".join(tle(n, i, r) for i, (n, r) in rows.items()) + "\n")

    def pst_lists(d):
        text = add_modes(add_frequencies(read(d / "Doppler.sqf"), chosen, names), chosen, names)
        out.write(d / "Doppler.sqf", text)
        freq = frequencies(text)
        for i, kinds in PST_GROUPS.items():
            old, new = pst_favorites(read(d / f"Satellites{i}.txt")), {}
            both = [(s, k) for k in (["ISS"] if i == 1 else []) + kinds for s in active.get(k, [])]
            for s, k in both:
                n = names[s.norad]
                if n not in new and (n in old or n in freq):
                    new[n] = old.get(n) or pst_block(n, freq[n], k)      # le calibrazioni salvate restano
            if new:
                out.write(d / f"Satellites{i}.txt", "".join(new.values()))

    check()                                       # durante lo scaricamento qualcuno puo' averli aperti
    job("SatPC32", satpc, satpc_orbits, satpc_lists)
    job("PstRotator", pst, pst_orbits, pst_lists)
    out.prune()
    if out.dir.exists():
        notes.append(L(f"Copia dei file precedenti: {out.dir}", f"Previous files saved in: {out.dir}"))
    return notes, warn
