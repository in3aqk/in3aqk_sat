"""Previsione passaggi dei satelliti radioamatoriali attivi, su misura per una stazione in valle."""
import html
import json
import math
import os
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone

import numpy as np
from PySide6.QtCore import QObject, QPointF, QRectF, QStandardPaths, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
    QFileDialog, QFormLayout, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPushButton, QScrollArea, QSpinBox, QSplitter, QSystemTrayIcon, QTableWidget,
    QTableWidgetItem, QTabWidget, QToolButton, QVBoxLayout, QWidget)

import core
import i18n
import report
import satpc
from i18n import L, T

BG, PANEL, GRID, TEXT, MUTED = "#11161d", "#19212b", "#334152", "#e6edf3", "#93a1b1"
GREEN, AMBER, RED, BLUE, VIOLET = "#3fb950", "#e3a008", "#f0605a", "#58a6ff", "#bc8cff"
STAR_COLORS = [MUTED, AMBER, BLUE, GREEN]

STYLE = f"""
* {{ color: {TEXT}; font-size: 13px; }}
QMainWindow, QDialog, QWidget {{ background: {BG}; }}
QTableWidget {{ background: {PANEL}; gridline-color: {GRID}; selection-background-color: #1f4b7a; border: 0; }}
QHeaderView::section {{ background: #222d3a; padding: 5px; border: 0; border-right: 1px solid {GRID}; }}
QPushButton, QToolButton, QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox {{
    background: #222d3a; border: 1px solid {GRID}; border-radius: 5px; padding: 5px 9px; }}
QPushButton:hover, QToolButton:hover {{ background: #2d3b4c; }}
QPushButton:disabled, QToolButton:disabled {{ color: {MUTED}; }}
QTabBar::tab {{ background: {BG}; padding: 7px 14px; }}
QTabBar::tab:selected {{ background: {PANEL}; border-bottom: 2px solid {BLUE}; }}
QTabWidget::pane {{ border: 1px solid {GRID}; }}
QGroupBox {{ border: 1px solid {GRID}; border-radius: 6px; margin-top: 10px; padding-top: 10px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; }}
"""


def mhz(pair):
    if not pair:
        return "—"
    a, b = pair
    return f"{a / 1e6:.3f}" + (f"–{b / 1e6:.3f}" if b != a else "")


def dur(s):
    return f"{int(s) // 60}:{int(s) % 60:02d}"


def countdown(s):
    s = int(s)
    if s <= 0:
        return T("in corso")
    return f"{s // 3600} h {s % 3600 // 60:02d} m" if s >= 3600 else f"{s // 60} m {s % 60:02d} s"


# ------------------------------------------------------------------ lavoro in background
def play(name):
    """Suona data/<name>.wav senza bloccare, con quello che offre il sistema; altrimenti il beep."""
    path = str(core.DATA / f"{name}.wav")
    try:
        if sys.platform == "win32":
            import winsound
            winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            return
        tool = next((t for t in ("afplay", "pw-play", "paplay", "aplay") if shutil.which(t)), None)
        if tool:
            env = dict(os.environ)      # il pacchetto Linux cambia le librerie: ai programmi esterni servono le originali
            if "LD_LIBRARY_PATH_ORIG" in env:
                env["LD_LIBRARY_PATH"] = env["LD_LIBRARY_PATH_ORIG"]
            elif getattr(sys, "frozen", False):
                env.pop("LD_LIBRARY_PATH", None)
            subprocess.Popen([tool, path], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
    except (OSError, RuntimeError):
        pass
    QApplication.beep()


class Worker(QObject):
    done = Signal(object)
    failed = Signal(str)
    status = Signal(str)

    def __init__(self, cfg, force):
        super().__init__()
        self.cfg, self.force = cfg, force

    def run(self):
        try:
            cfg, warn = self.cfg, []
            self.status.emit(T("Scarico attività AMSAT, orbite e frequenze…"))
            sats, unmatched = core.load_satellites(cfg, warn, self.force)
            try:
                terrain = core.terrain_horizon(cfg["lat"], cfg["lon"], cfg["alt"] + cfg["ant_height"],
                                               self.status.emit)
            except OSError as e:
                terrain = np.zeros(180)
                warn.append(L(f"Profilo dei monti non disponibile, orizzonte piatto ({e})",
                              f"Mountain profile not available, flat horizon ({e})"))
            self.status.emit(T("Calcolo i passaggi…"))
            passes = core.find_passes(cfg, core.active(cfg, sats), terrain, time.time(), cfg["hours"])
            self.done.emit({"sats": sats, "unmatched": unmatched, "terrain": terrain,
                            "passes": passes, "warn": warn})
        except Exception as e:                       # mostrato all'utente nella finestra
            self.failed.emit(f"{type(e).__name__}: {e}")


class Updater(Worker):
    """Aggiorna i file di SatPC32 e PstRotator."""
    def run(self):
        try:
            a, b = satpc.find(self.cfg)
            for name, key, folder in (("SatPC32", "satpc_on", a), ("PstRotator", "pst_on", b)):
                if self.cfg[key] and not folder:
                    raise RuntimeError(L(f"{name} non trovato, non modifico nulla", f"{name} not found, nothing changed"))
            self.done.emit(satpc.update(self.cfg, a if self.cfg["satpc_on"] else None, b if self.cfg["pst_on"] else None,
                                        self.cfg["ext_groups"], self.status.emit, self.force == "install"))
        except Exception as e:                       # mostrato all'utente nella finestra
            self.failed.emit(f"{type(e).__name__}: {e}")


# ------------------------------------------------------------------ mappa del mondo
class WorldMap(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win, self.zoom, self.center, self.drag = win, 1.0, QPointF(11, 20), None
        self.setMinimumSize(420, 230)
        self.setToolTip(T("Rotella: zoom · trascina: sposta · doppio clic: ripristina"))
        self.land = QPainterPath()
        for ring in json.loads((core.DATA / "world.json").read_text(encoding="utf8")):
            self.land.addPolygon(QPolygonF([QPointF(x, -y) for x, y in ring]))
            self.land.closeSubpath()

    def scale(self):
        return max(self.width() / 360, self.height() / 180) * self.zoom

    def xy(self, lat, lon):
        k = self.scale()
        return QPointF(self.width() / 2 + (lon - self.center.x()) * k,
                       self.height() / 2 - (lat - self.center.y()) * k)

    def wheelEvent(self, e):
        self.zoom = min(12, max(1, self.zoom * 1.0015 ** e.angleDelta().y()))
        self.clamp()

    def mousePressEvent(self, e):
        self.drag = e.position()

    def mouseMoveEvent(self, e):
        if self.drag is not None:
            d, self.drag = e.position() - self.drag, e.position()
            self.center += QPointF(-d.x() / self.scale(), d.y() / self.scale())
            self.clamp()

    def mouseReleaseEvent(self, e):
        self.drag = None

    def mouseDoubleClickEvent(self, e):
        self.zoom, self.center = 1.0, QPointF(11, 20)
        self.clamp()

    def clamp(self):
        k = self.scale()
        mx, my = max(0, 180 - self.width() / 2 / k), max(0, 90 - self.height() / 2 / k)
        self.center = QPointF(min(mx, max(-mx, self.center.x())), min(my, max(-my, self.center.y())))
        self.update()

    def resizeEvent(self, e):
        self.clamp()

    def track(self, p, lat, lon, pen):
        p.setPen(pen)
        for i in range(1, len(lat)):
            if abs(lon[i] - lon[i - 1]) < 180:
                p.drawLine(self.xy(lat[i - 1], lon[i - 1]), self.xy(lat[i], lon[i]))

    def footprint(self, p, lat, lon, alt, color):
        r = math.acos(6371 / (6371 + alt))
        la, lo, b = math.radians(lat), math.radians(lon), np.linspace(0, 2 * math.pi, 121)
        y = np.arcsin(math.sin(la) * math.cos(r) + math.cos(la) * math.sin(r) * np.cos(b))
        x = lo + np.arctan2(np.sin(b) * math.sin(r) * math.cos(la), math.cos(r) - math.sin(la) * np.sin(y))
        self.track(p, np.degrees(y), (np.degrees(x) + 180) % 360 - 180, QPen(QColor(color), 1.4))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#0d1b2a"))
        now, k = time.time(), self.scale()
        p.save()
        p.translate(self.xy(0, 0))
        p.scale(k, k)
        pen = QPen(QColor("#5d7288"), 0)
        p.setPen(pen)
        p.setBrush(QColor("#2b3b4b"))
        p.drawPath(self.land)
        p.restore()
        # notte
        sla, slo = core.sun_position(now)
        sla = sla if abs(sla) > .1 else .1
        pole = -90 if sla > 0 else 90
        pts = [self.xy(pole, -180)] + [
            self.xy(math.degrees(math.atan(-math.cos(math.radians(x - slo)) / math.tan(math.radians(sla)))), x)
            for x in range(-180, 181, 3)] + [self.xy(pole, 180)]
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 90))
        p.drawPolygon(QPolygonF(pts))
        p.setBrush(Qt.NoBrush)
        sel = self.win.selected
        if sel:
            la, lo, alt = core.subpoint(sel.sat.rec, sel.t)
            self.track(p, la, lo, QPen(QColor(MUTED), 1.5, Qt.DashLine))
            for a, b, inside in sel.stretches:
                self.track(p, la[a:b + 1], lo[a:b + 1], QPen(QColor(GREEN if inside else AMBER), 3.5))
        p.setFont(QFont(self.font().family(), 10))
        for s in self.win.map_sats():
            la, lo, alt = (float(v[0]) for v in core.subpoint(s.rec, now))
            if math.isnan(la):
                continue
            hot = bool(sel and sel.sat is s)
            if hot:
                self.footprint(p, la, lo, alt, AMBER)
            q = self.xy(la, lo)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(AMBER if hot else BLUE))
            p.drawEllipse(q, 5 if hot else 3, 5 if hot else 3)
            p.setBrush(Qt.NoBrush)
            p.setPen(QColor(AMBER if hot else TEXT))
            p.drawText(q + QPointF(7, 4), s.label if hot else s.name)
        q = self.xy(self.win.cfg["lat"], self.win.cfg["lon"])
        p.setPen(QPen(QColor(RED), 2))
        p.drawLine(q - QPointF(6, 0), q + QPointF(6, 0))
        p.drawLine(q - QPointF(0, 6), q + QPointF(0, 6))
        p.drawText(q + QPointF(8, -6), self.win.cfg["callsign"])


# ------------------------------------------------------------------ orizzonte: vista polare
class HorizonBase(QWidget):
    """Dati comuni alle due viste a 360 gradi."""
    def __init__(self, win):
        super().__init__()
        self.win, self.hover = win, None
        self.setMouseTracking(True)
        self.setMinimumSize(300, 260)

    def leaveEvent(self, _):
        self.hover = None
        self.update()

    def curves(self):
        t = self.win.terrain
        ter = np.interp(np.arange(360), np.arange(0, 362, 2), np.append(t, t[0]))
        return ter, core.effective_horizon(self.win.cfg, t)

    def beam_top(self, b):
        """Bordo superiore del lobo, o None se non limita l'elevazione in ogni direzione."""
        c = self.win.cfg
        if c["rotor"] not in ("az", "azel"):
            return None
        top = c["tilt" if c["rotor"] == "az" else "el_max"] + core.beam(c, b) / 2
        return top if top < 90 else None

    def readout(self, az):
        ter, eff = self.curves()
        i = int(az) % 360
        return f"Az {i}° {T(core.sector_of(i))}   " + L(
            f"antenna: monti fino a {ter[i]:.0f}°   satellite: minimo {eff[i]:.0f}°",
            f"antenna: mountains up to {ter[i]:.0f}°   satellite: minimum {eff[i]:.0f}°")

    def peak_at(self, az):
        """Cima piu' vicina alla direzione indicata, entro 2 gradi."""
        near = [(abs((k[0] - az + 180) % 360 - 180), k) for k in self.win.peaks]
        gap, k = min(near, default=(9, None))
        return f"▲ {k[4]} {k[2]:.0f} m, {k[3]:.0f} km" if gap <= 2 else ""

    def label_peaks(self, p):
        """Nomi inclinati sopra il profilo: prima le cime piu' alte, poi quelle per cui resta posto."""
        used = []
        f = p.font()
        small = QFont(f)
        small.setPixelSize(11)
        p.setFont(small)
        for az, el, _, _, name in self.win.peaks:
            q = self.pt(az, el)
            if any(abs(q.x() - x) < 17 for x in used):
                continue
            used.append(q.x())
            p.setPen(QPen(QColor(MUTED), 1))
            p.drawLine(q, q + QPointF(0, -7))
            p.save()
            p.translate(q + QPointF(3, -9))
            wide = q.x() + p.fontMetrics().horizontalAdvance(name) / 2 + 12 > self.width()
            p.rotate(-90 if wide else -60)      # vicino al bordo destro resta dritto per non uscire
            p.setPen(QColor(TEXT))
            p.drawText(0, 0, name)
            p.restore()
        p.setFont(f)


class Polar(HorizonBase):
    def geom(self):
        r = min(self.width(), self.height() - 36) / 2 - 24
        return QPointF(self.width() / 2, (self.height() + 34) / 2), max(r, 10)

    def pt(self, az, el):
        c, r = self.geom()
        d, a = r * (90 - max(0, el)) / 90, math.radians(az)
        return QPointF(c.x() + d * math.sin(a), c.y() - d * math.cos(a))

    def mouseMoveEvent(self, e):
        c, _ = self.geom()
        d = e.position() - c
        self.hover = math.degrees(math.atan2(d.x(), -d.y())) % 360
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c, r = self.geom()
        ter, eff = self.curves()
        disc = QPainterPath()
        disc.addEllipse(c, r, r)
        p.fillPath(disc, QColor(PANEL))
        for vals, col in ((eff, QColor(240, 96, 90, 70)), (ter, QColor(120, 105, 85, 210))):
            path = QPainterPath(disc)
            inner = QPainterPath()
            inner.addPolygon(QPolygonF([self.pt(a, vals[a]) for a in range(360)]))
            inner.closeSubpath()
            p.fillPath(path.subtracted(inner), col)
        for el in (0, 30, 60):
            p.setPen(QPen(QColor(GRID), 1))
            p.drawEllipse(c, r * (90 - el) / 90, r * (90 - el) / 90)
            if el:
                p.setPen(QColor(MUTED))
                p.drawText(self.pt(0, el) + QPointF(3, -2), f"{el}°")
        for i, name in enumerate(core.SECTORS):
            p.setPen(QPen(QColor(GRID), 1))
            p.drawLine(c, self.pt(i * 45, 0))
            q = c + (self.pt(i * 45, 0) - c) * (1 + 13 / r)
            p.setPen(QColor(TEXT))
            p.drawText(QRectF(q.x() - 20, q.y() - 10, 40, 20), Qt.AlignCenter, T(name))
        s = self.win.selected
        if s:
            pts = [self.pt(a, e) for a, e in zip(s.az, s.el)]
            p.setPen(QPen(QColor(TEXT), 1.5, Qt.DashLine))
            p.drawPolyline(QPolygonF(pts))
            for a, b, inside in s.stretches:
                p.setPen(QPen(QColor(GREEN if inside else AMBER), 4))
                p.drawPolyline(QPolygonF(pts[a:b + 1]))
            p.setPen(QColor(TEXT))
            p.drawText(pts[0] + QPointF(5, 5), "AOS")
            p.drawText(pts[-1] + QPointF(5, 5), "LOS")
            now = time.time()
            if s.aos <= now <= s.los:
                i = int(np.searchsorted(s.t, now))
                p.setBrush(QColor(AMBER))
                p.drawEllipse(pts[min(i, len(pts) - 1)], 6, 6)
        p.setPen(QColor(TEXT))
        if self.hover is not None:
            p.setPen(QPen(QColor(AMBER), 1))
            p.drawLine(c, self.pt(self.hover, 0))
        p.drawText(QRectF(4, 0, self.width() - 8, 36), Qt.AlignLeft | Qt.TextWordWrap,
                   self.readout(self.hover) + "   " + self.peak_at(self.hover) if self.hover is not None
                   else T("Marrone: monti · verde: utile nel lobo · arancione: utile ma fuori lobo"))


# ------------------------------------------------------------------ orizzonte: panorama
class Panorama(HorizonBase):
    L, R, T, B = 40, 12, 44, 40

    def pt(self, az, el):
        w, h = self.width() - self.L - self.R, self.height() - self.T - self.B
        return QPointF(self.L + az / 360 * w, self.T + (90 - el) / 90 * h)

    def mouseMoveEvent(self, e):
        x = (e.position().x() - self.L) / (self.width() - self.L - self.R) * 360
        self.hover = x if 0 <= x < 360 else None
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        ter, eff = self.curves()
        area = QRectF(self.pt(0, 90), self.pt(360, 0))
        p.fillRect(area, QColor(PANEL))

        def fill(vals, color):
            poly = [self.pt(0, 0)] + [self.pt(a, vals[a % 360]) for a in range(361)] + [self.pt(360, 0)]
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(color) if isinstance(color, str) else color)
            p.drawPolygon(QPolygonF(poly))
            p.setBrush(Qt.NoBrush)
        fill(eff, QColor(240, 96, 90, 70))
        fill(ter, QColor(120, 105, 85, 210))
        for el in range(0, 91, 15):
            p.setPen(QPen(QColor(GRID), 1))
            p.drawLine(self.pt(0, el), self.pt(360, el))
            p.setPen(QColor(MUTED))
            p.drawText(QRectF(0, self.pt(0, el).y() - 9, self.L - 6, 18), Qt.AlignRight | Qt.AlignVCenter, f"{el}°")
        p.setPen(QPen(QColor(RED), 2))
        p.drawPolyline(QPolygonF([self.pt(a, eff[a % 360]) for a in range(361)]))
        self.label_peaks(p)
        for b, col, name in (("V", BLUE, "VHF"), ("U", VIOLET, "UHF")):
            y = self.beam_top(b)
            if y is None:
                continue
            p.setPen(QPen(QColor(col), 1.5, Qt.DashLine))
            p.drawLine(self.pt(0, y), self.pt(360, y))
            p.drawText(QRectF(0, 20 if b == "V" else 2, self.width() - self.R, 18), Qt.AlignRight | Qt.AlignVCenter, L(f"Lobo {name} −3 dB: {y:.0f}°", f"{name} beam −3 dB: {y:.0f}°"))
        for i in range(9):
            x = self.pt(i * 45, 0)
            n = core.SECTORS[i % 8]
            idx = [a for a in range(360) if core.sector_of(a) == n]
            p.setPen(QColor(TEXT))
            p.drawText(QRectF(x.x() - 40, x.y() + 3, 80, 34).intersected(QRectF(0, 0, self.width(), 9999)),
                       Qt.AlignHCenter, f"{T(n)}\nmin {np.median(eff[idx]):.0f}°")
        s = self.win.selected
        if s:
            for i in range(1, len(s.t)):
                if abs(s.az[i] - s.az[i - 1]) < 180:
                    p.setPen(QPen(QColor((GREEN if s.beam[i] else AMBER) if s.ok[i] else TEXT), 4 if s.ok[i] else 1.3))
                    p.drawLine(self.pt(s.az[i - 1], s.el[i - 1]), self.pt(s.az[i], s.el[i]))
        p.setPen(QColor(TEXT))
        if self.hover is not None:
            p.drawText(8, 16, self.readout(self.hover))
            p.setPen(QPen(QColor(AMBER), 1))
            p.drawLine(self.pt(self.hover, 0), self.pt(self.hover, 90))
        else:
            p.drawText(8, 16, T("Marrone: monti · linea rossa: elevazione minima · verde: utile nel lobo · arancione: fuori lobo"))
        p.setPen(QColor(MUTED))
        p.drawText(8, 34, T("Passa il mouse per leggere i valori in ogni direzione") if self.hover is None
                   else self.peak_at(self.hover))


# ------------------------------------------------------------------ impostazioni
class Settings(QDialog):
    def __init__(self, cfg, parent):
        super().__init__(parent)
        self.setWindowTitle(T("Impostazioni stazione"))
        self.cfg, self.busy = dict(cfg), False
        outer, cols = QVBoxLayout(self), QHBoxLayout()
        outer.addLayout(cols)
        left, right = QVBoxLayout(), QVBoxLayout()
        cols.addLayout(left)
        cols.addLayout(right)
        g = QGroupBox(T("Stazione"))
        f = QFormLayout(g)
        self.lang = QComboBox()
        for code, name in i18n.LANGS.items():
            self.lang.addItem(name, code)
        self.lang.setCurrentIndex(self.lang.findData(cfg["lang"]))
        f.addRow("Language / Lingua", self.lang)
        self.names = QComboBox()
        for code, name in (("it", T("Italiani, se esistono")), ("local", T("Locali"))):
            self.names.addItem(name, code)
        self.names.setCurrentIndex(self.names.findData(cfg["peak_names"]))
        f.addRow(T("Nomi dei monti"), self.names)
        self.call = QLineEdit(cfg["callsign"])
        self.loc = QLineEdit(cfg["locator"])
        self.lat = self.spin(-90, 90, cfg["lat"], 5)
        self.lon = self.spin(-180, 180, cfg["lon"], 5)
        self.alt = self.spin(-400, 6000, cfg["alt"], 0, T(" m s.l.m."))
        self.height_ = self.spin(0, 100, cfg["ant_height"], 1, T(" m dal suolo"))
        self.auto = QPushButton(T("Quota dal modello del terreno"))
        self.auto.clicked.connect(self.get_alt)
        for n, w in ((T("Nominativo"), self.call), (T("Locatore"), self.loc), (T("Latitudine"), self.lat),
                     (T("Longitudine"), self.lon), (T("Quota"), self.alt), ("", self.auto),
                     (T("Altezza antenna"), self.height_)):
            f.addRow(n, w)
        self.loc.textEdited.connect(self.from_loc)
        self.lat.valueChanged.connect(self.from_coord)
        self.lon.valueChanged.connect(self.from_coord)
        left.addWidget(g)
        g = QGroupBox(T("Antenne e rotore"))
        f = self.ant = QFormLayout(g)
        self.rotor = QComboBox()
        for k, name in core.ROTORS.items():
            self.rotor.addItem(T(name), k)
        self.rotor.setCurrentIndex(self.rotor.findData(cfg["rotor"]))
        f.addRow(T("Puntamento"), self.rotor)
        self.gv, self.bv = self.antenna("VHF", cfg["gain_v"], cfg["beam_v"])
        self.gu, self.bu = self.antenna("UHF", cfg["gain_u"], cfg["beam_u"])
        self.tilt = self.spin(0, 90, cfg["tilt"], 0, "°")
        self.elmax = self.spin(10, 90, cfg["el_max"], 0, "°")
        self.faz = self.spin(0, 359, cfg["fixed_az"], 0, "°")
        f.addRow(T("Inclinazione fissa"), self.tilt)
        f.addRow(T("Elevazione massima del rotore"), self.elmax)
        f.addRow(T("Direzione (azimut)"), self.faz)
        self.rotor.currentIndexChanged.connect(self.pointing)
        self.pointing()
        left.addWidget(g)
        g = QGroupBox(T("Accensione PC via rete (Wake-on-LAN)"))
        f = QFormLayout(g)
        self.wname, self.wmac, self.waddr, self.whost = (
            QLineEdit(cfg[k]) for k in ("wol_name", "wol_mac", "wol_addr", "wol_host"))
        self.whost.setPlaceholderText(T("per sapere quando è pronto, es. 192.168.1.2"))
        self.wname.setPlaceholderText(T("nome"))
        self.wmac.setPlaceholderText("MAC 01:23:45:67:89:AB")
        self.waddr.setPlaceholderText(T("facoltativo, es. 192.168.1.255"))
        row = QHBoxLayout()
        row.addWidget(self.wname, 1)
        row.addWidget(self.wmac, 2)
        f.addRow("PC", row)
        f.addRow(T("Indirizzo di rete"), self.waddr)
        f.addRow(T("IP desktop remoto"), self.whost)
        left.addWidget(g)
        left.addStretch()
        g = QGroupBox(T("Direzioni (auto = dai monti)"))
        gr = QGridLayout(g)
        self.sec = {}
        for i, n in enumerate(core.SECTORS):
            c = QComboBox()
            for rule in (core.AUTO, core.YES, core.NO):
                c.addItem(T(rule), rule)
            c.setCurrentIndex(c.findData(cfg["sectors"].get(n, core.AUTO)))
            self.sec[n] = c
            gr.addWidget(QLabel(T(n)), i % 4, i // 4 * 2)
            gr.addWidget(c, i % 4, i // 4 * 2 + 1)
        self.bonus = self.spin(0, 45, cfg["open_bonus"], 0, "°")
        self.block = self.spin(0, 90, cfg["blocked_el"], 0, "°")
        gr.addWidget(QLabel(T("«ricevo»: tolleranza sotto i monti")), 4, 0, 1, 3)
        gr.addWidget(self.bonus, 4, 3)
        gr.addWidget(QLabel(T("«non ricevo»: chiuso fino a")), 5, 0, 1, 3)
        gr.addWidget(self.block, 5, 3)
        right.addWidget(g)
        g = QGroupBox(T("Previsione e avvisi"))
        f = QFormLayout(g)
        self.hours, self.days, self.lead, self.heard = QSpinBox(), QSpinBox(), QSpinBox(), QSpinBox()
        for w, lo, hi, k, suf in ((self.hours, 6, 120, "hours", T(" ore")), (self.days, 1, 30, "days", T(" giorni")),
                                  (self.heard, 1, 500, "min_heard", T(" ascolti")),
                                  (self.lead, 0, 120, "lead_min", T(" minuti prima"))):
            w.setRange(lo, hi)
            w.setSuffix(suf)
            w.setValue(cfg[k])
        self.link = QComboBox()
        for k, name in core.LINKS.items():
            self.link.addItem(T(name), k)
        self.link.setCurrentIndex(self.link.findData(cfg["link"]))
        self.stars = QComboBox()
        self.stars.addItems([T(x) for x in core.STAR_TEXT[1:]])
        self.stars.setCurrentIndex(cfg["alert_stars"] - 1)
        self.sounds = QCheckBox(T("attivi"))
        self.sounds.setChecked(cfg["sounds"])
        sound = QHBoxLayout()
        sound.addWidget(self.sounds, 1)
        for name, text in (("soon", T("Preavviso")), ("sat", T("Satellite")), ("pc", "PC")):
            b = QPushButton("▶ " + text)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, n=name: play(n))
            sound.addWidget(b)
        self.tle_start = QCheckBox(T("scarica sempre"))
        self.tle_start.setChecked(cfg["tle_start"])
        self.url = QLineEdit(cfg["tle_url"])
        self.url.setPlaceholderText(T("https://… (facoltativo)"))
        for n, w in ((T("Orizzonte temporale"), self.hours), (T("Attività AMSAT ultimi"), self.days),
                     (T("Attivo da almeno"), self.heard), (T("Verso preferito"), self.link), (T("Avviso"), self.lead), (T("Avvisa da qualità"), self.stars), (T("Suoni"), sound), (T("TLE all'avvio"), self.tle_start), (T("Fonte TLE aggiuntiva"), self.url)):
            f.addRow(n, w)
        right.addWidget(g)
        right.addStretch()
        b = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        b.button(QDialogButtonBox.Save).setText(T("Salva"))
        b.button(QDialogButtonBox.Cancel).setText(T("Annulla"))
        b.accepted.connect(self.save)
        b.rejected.connect(self.reject)
        outer.addWidget(b)

    def antenna(self, name, gain, width):
        """Riga di una banda: modello, guadagno e lobo. Scegliere un modello scrive il guadagno tipico."""
        kind, g, b = QComboBox(), self.spin(-5, 30, gain, 1, " dBi"), self.spin(0, 180, width, 0, "°")
        b.setSpecialValueText("auto")
        for text, dbi in core.ANTENNAS:
            kind.addItem(T(text), dbi)
        kind.addItem(T("Personalizzata"), None)

        def match():
            kind.setCurrentIndex(next((i for i, (_, dbi) in enumerate(core.ANTENNAS) if abs(dbi - g.value()) < .05),
                                      len(core.ANTENNAS)))

        def chosen(i):
            if kind.itemData(i) is not None:
                g.setValue(kind.itemData(i))
                b.setValue(0)
        match()
        g.valueChanged.connect(match)
        kind.activated.connect(chosen)
        box = QHBoxLayout()
        for w in (kind, g, QLabel(T("lobo")), b):
            box.addWidget(w, 1 if w is kind else 0)
        self.ant.addRow(T("Antenna") + " " + name, box)
        return g, b

    def pointing(self):
        """Mostra solo i campi che servono al puntamento scelto."""
        k = self.rotor.currentData()
        self.ant.setRowVisible(self.tilt, k in ("az", "fixed"))
        self.ant.setRowVisible(self.elmax, k == "azel")
        self.ant.setRowVisible(self.faz, k == "fixed")

    @staticmethod
    def spin(lo, hi, v, dec, suffix=""):
        s = QDoubleSpinBox()
        s.setDecimals(dec)
        s.setRange(lo, hi)
        s.setSuffix(suffix)
        s.setValue(v)
        return s

    def from_loc(self, text):
        try:
            la, lo = core.locator_to_latlon(text)
        except ValueError:
            return
        self.busy = True
        self.lat.setValue(la)
        self.lon.setValue(lo)
        self.busy = False

    def from_coord(self):
        if not self.busy:
            self.loc.setText(core.latlon_to_locator(self.lat.value(), self.lon.value()))

    def get_alt(self):
        try:
            self.alt.setValue(core.ground_elevation(self.lat.value(), self.lon.value()))
        except (OSError, ValueError, KeyError) as e:
            QMessageBox.warning(self, T("Quota"), L(f"Quota non disponibile: {e}", f"Altitude not available: {e}"))

    def save(self):
        try:
            core.locator_to_latlon(self.loc.text())
        except ValueError as e:
            QMessageBox.warning(self, T("Locatore"), str(e))
            return
        if self.url.text().strip() and not self.url.text().strip().startswith(("http://", "https://")):
            QMessageBox.warning(self, "TLE", T("L'indirizzo deve iniziare con http:// o https://"))
            return
        try:
            if self.wmac.text().strip():
                core.parse_mac(self.wmac.text())
            if self.waddr.text().strip():
                core.parse_addr(self.waddr.text())
            if self.whost.text().strip():
                core.parse_addr(self.whost.text(), 3389)
        except ValueError as e:
            QMessageBox.warning(self, "Wake-on-LAN", str(e))
            return
        moved = max(abs(self.lat.value() - self.cfg["lat"]), abs(self.lon.value() - self.cfg["lon"])) > .003
        if moved and self.alt.value() == self.cfg["alt"]:
            self.get_alt()          # nuova posizione con la quota vecchia: la ricava dal terreno
        self.cfg.update(
            lang=self.lang.currentData(), peak_names=self.names.currentData(), callsign=self.call.text().strip().upper(), locator=self.loc.text().strip().upper(),
            lat=self.lat.value(), lon=self.lon.value(), alt=self.alt.value(), ant_height=self.height_.value(),
            gain_v=self.gv.value(), gain_u=self.gu.value(), beam_v=self.bv.value(), beam_u=self.bu.value(),
            rotor=self.rotor.currentData(), tilt=self.tilt.value(), el_max=self.elmax.value(), fixed_az=self.faz.value(),
            sectors={n: c.currentData() for n, c in self.sec.items()}, open_bonus=self.bonus.value(),
            blocked_el=self.block.value(), link=self.link.currentData(), hours=self.hours.value(), days=self.days.value(),
            lead_min=self.lead.value(), min_heard=self.heard.value(), alert_stars=self.stars.currentIndex() + 1, sounds=self.sounds.isChecked(), tle_start=self.tle_start.isChecked(), tle_url=self.url.text().strip(),
            wol_name=self.wname.text().strip(), wol_mac=self.wmac.text().strip(), wol_addr=self.waddr.text().strip(),
            wol_host=self.whost.text().strip())
        self.accept()


class PrintDialog(QDialog):
    def __init__(self, sats, active, saved, parent):
        super().__init__(parent)
        self.setWindowTitle(T("Stampa passaggi in PDF"))
        self.resize(720, 520)
        saved = saved or {}
        lay, cols = QVBoxLayout(self), QHBoxLayout()
        lay.addLayout(cols, 1)

        g = QGroupBox(T("Satelliti"))
        gl = QVBoxLayout(g)
        pick = QHBoxLayout()
        for text, prio in [(T("Tutti"), None), (T("Nessuno"), -1)]:
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, k=prio: self.check(lambda s: k is None))
            pick.addWidget(b)
        b = QPushButton(T("Più attivi"))
        ids = {s.norad for s in active}
        b.clicked.connect(lambda: self.check(lambda s: s.norad in ids))
        pick.addWidget(b)
        only = QComboBox()
        only.addItems([T("Solo tipo…")] + [T(x) for x in core.PRIORITY])
        only.activated.connect(lambda i: i and self.check(lambda s: s.modes[0]["prio"] == i - 1))
        pick.addWidget(only)
        gl.addLayout(pick)
        self.list = QListWidget()
        on, off = set(saved.get("on", [])), set(saved.get("off", []))
        on |= {s.norad for s in active} - off      # senza scelte salvate: solo i piu' attivi
        for s in sats:
            it = QListWidgetItem(f"{s.label}  ·  {s.modes[0]['mode']}  ·  ↓ {mhz(s.modes[0]['tx']['dl'])}")
            it.setData(Qt.UserRole, s.norad)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if s.norad in on else Qt.Unchecked)
            self.list.addItem(it)
        self.sats = {s.norad: s for s in sats}
        gl.addWidget(self.list)
        cols.addWidget(g, 1)

        right = QVBoxLayout()
        g = QGroupBox(T("Passaggi"))
        f = QFormLayout(g)
        self.first, self.days, self.quality = QComboBox(), QSpinBox(), QComboBox()
        self.first.addItems([T("Da oggi"), T("Da domani")])
        self.first.setCurrentIndex(saved.get("first", 1))
        self.days.setRange(1, 10)
        self.days.setValue(saved.get("days", 3))
        self.quality.addItems([T("Tutti i passaggi"), T("Da marginale"), T("Da buono"), T("Solo ottimi")])
        self.quality.setCurrentIndex(saved.get("quality", 2))
        self.h0, self.h1 = QSpinBox(), QSpinBox()
        self.h0.setRange(0, 23)
        self.h1.setRange(1, 24)
        self.h0.setValue(saved.get("h0", 0))
        self.h1.setValue(saved.get("h1", 24))
        hl = QHBoxLayout()
        for w in (QLabel(T("dalle")), self.h0, QLabel(T("alle")), self.h1):
            hl.addWidget(w)
        self.clashes = QCheckBox(T("Anche quelli che coincidono"))
        self.clashes.setToolTip(T("Passaggi contemporanei a uno più importante, stampati in grigio"))
        self.clashes.setChecked(saved.get("clashes", False))
        for n, w in ((T("Inizio"), self.first), (T("Giorni"), self.days), (T("Qualità"), self.quality), (T("Ora AOS"), hl),
                     ("", self.clashes)):
            f.addRow(n, w)
        right.addWidget(g)
        g = QGroupBox(T("Cosa stampare"))
        pl = QVBoxLayout(g)
        self.parts = {}
        for k, text in report.PARTS.items():
            self.parts[k] = QCheckBox(T(text))
            self.parts[k].setChecked(k in saved.get("parts", report.PARTS))
            pl.addWidget(self.parts[k])
        right.addWidget(g)
        right.addStretch()
        cols.addLayout(right, 1)
        note = QLabel(T("Oltre i 5 giorni gli orari possono spostarsi: ristampa con TLE aggiornati."))
        note.setStyleSheet(f"color: {MUTED};")
        lay.addWidget(note)
        b = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        b.button(QDialogButtonBox.Save).setText(T("Crea PDF…"))
        b.button(QDialogButtonBox.Cancel).setText(T("Annulla"))
        b.accepted.connect(self.confirm)
        b.rejected.connect(self.reject)
        lay.addWidget(b)

    def items(self):
        return [self.list.item(i) for i in range(self.list.count())]

    def check(self, rule):
        for it in self.items():
            it.setCheckState(Qt.Checked if rule(self.sats[it.data(Qt.UserRole)]) else Qt.Unchecked)

    def chosen(self):
        return [self.sats[it.data(Qt.UserRole)] for it in self.items() if it.checkState() == Qt.Checked]

    def confirm(self):
        if not self.chosen():
            QMessageBox.warning(self, "PDF", T("Seleziona almeno un satellite."))
        elif self.h0.value() == self.h1.value():
            QMessageBox.warning(self, "PDF", T("L'ora di inizio e quella di fine coincidono."))
        else:
            self.accept()

    def choices(self):
        """Scelte da ricordare per la volta successiva."""
        return {"on": [s.norad for s in self.chosen()],
                "off": [it.data(Qt.UserRole) for it in self.items() if it.checkState() != Qt.Checked],
                "first": self.first.currentIndex(), "days": self.days.value(), "quality": self.quality.currentIndex(),
                "h0": self.h0.value(), "h1": self.h1.value(), "clashes": self.clashes.isChecked(),
                "parts": [k for k, c in self.parts.items() if c.isChecked()]}


# ------------------------------------------------------------------ finestra principale
class Cell(QTableWidgetItem):
    """Cella ordinabile per valore invece che per testo."""
    def __init__(self, text, key=None, color=None, obj=None):
        super().__init__(text)
        self.key = text if key is None else key
        if color:
            self.setForeground(QColor(color))
        if obj is not None:
            self.setData(Qt.UserRole, obj)

    def __lt__(self, other):
        return self.key < other.key


def table(headers):
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().hide()
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    return t


class Details(QDialog):
    """Finestra con tutti i dati del passaggio selezionato; resta aperta e segue la selezione."""
    def __init__(self, win):
        super().__init__(win)
        self.resize(900, 640)
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.info.setAlignment(Qt.AlignTop)
        self.info.setMargin(8)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(self.info)
        self.polar = Polar(win)
        self.beacon = QLabel()
        self.beacon.setMargin(8)
        self.beacon.setWordWrap(True)
        self.beacon.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.track = table([T("Ora"), T("Azimut"), T("Elevazione"), T("Distanza km"), "Downlink MHz", "Uplink MHz", "Beacon MHz",
                            T("Segnale dB"), T("Utile")])
        self.track.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        top = QHBoxLayout()
        top.addWidget(scroll, 3)
        top.addWidget(self.polar, 2)
        lay = QVBoxLayout(self)
        lay.addLayout(top, 3)
        lay.addWidget(self.beacon)
        lay.addWidget(self.track, 2)


class Programs(QDialog):
    """Cosa aggiornare in SatPC32 e PstRotator, e dove si trovano."""
    def __init__(self, cfg, parent, install=False):
        super().__init__(parent)
        self.setWindowTitle(T("Installa le liste IN3AQK") if install else T("Aggiorna SatPC32 e PstRotator"))
        self.setMinimumWidth(620)
        self.cfg, self.rows = dict(cfg), []
        self.auto = satpc.find({**cfg, "satpc_dir": "", "pst_dir": ""})
        v, g = QVBoxLayout(self), QGridLayout()
        v.addLayout(g)
        for i, (name, key, folder) in enumerate(zip(("SatPC32", "PstRotator"), ("satpc", "pst"), satpc.find(cfg))):
            on, path, b = QCheckBox(name), QLineEdit(str(folder or "")), QPushButton(T("Sfoglia…"))
            on.setChecked(cfg[key + "_on"])
            path.setPlaceholderText(T("Cartella non trovata: indicala con Sfoglia"))
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, o=on, p=path: self.browse(o, p))
            for j, w in enumerate((on, path, b)):
                g.addWidget(w, i, j)
            self.rows.append((key, on, path))
        self.groups = QCheckBox(T("Aggiorna anche gruppi e frequenze"))
        self.groups.setChecked(cfg["ext_groups"])
        self.groups.setVisible(not install)
        v.addWidget(self.groups)
        note = QLabel(T("Punto di partenza per un PC nuovo: mette in SatPC32 e PstRotator frequenze, gruppi, nomi e preferiti di IN3AQK, "
                        "poi scarica le orbite. Sostituisce le liste presenti, comprese le tue calibrazioni; dei file modificati resta una copia. "
                        "Radio, porte e rotore restano da impostare. I programmi devono essere chiusi.") if install else T("Le orbite vengono sempre aggiornate. I gruppi sono rifatti con i satelliti attivi secondo AMSAT negli ultimi 30 giorni "
                        "e si aggiungono le frequenze mancanti; quelle già presenti non cambiano. I programmi devono essere chiusi. "
                        "Dei file modificati resta una copia."))
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {MUTED};")
        v.addWidget(note)
        b = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        b.button(QDialogButtonBox.Ok).setText(T("Installa") if install else T("Aggiorna"))
        b.button(QDialogButtonBox.Cancel).setText(T("Annulla"))
        b.accepted.connect(self.save)
        b.rejected.connect(self.reject)
        v.addWidget(b)

    def browse(self, on, path):
        d = QFileDialog.getExistingDirectory(self, on.text(), path.text())
        if d:
            path.setText(d)
            on.setChecked(True)

    def save(self):
        """Prima di accettare controlla che i programmi scelti siano presenti e chiusi."""
        checks = ((satpc.is_satpc, T("Non è la cartella dati di SatPC32 (manca SatFiles.SQF o Doppler.SQF).")),
                  (satpc.is_pst, T("Non è la cartella di PstRotator (manca PstRotator.exe).")))
        if not any(on.isChecked() for _, on, _ in self.rows):
            QMessageBox.warning(self, self.windowTitle(), T("Scegli almeno un programma."))
            return
        for (key, on, path), (good, error), auto in zip(self.rows, checks, self.auto):
            text = path.text().strip()
            if on.isChecked() and not (text and good(core.Path(text))):
                QMessageBox.warning(self, self.windowTitle(), error if text else L(
                    f"{on.text()} non trovato: indica la cartella con Sfoglia oppure togli la spunta.",
                    f"{on.text()} not found: choose its folder with Browse or untick it."))
                return
            self.cfg[key + "_dir"] = "" if not text or core.Path(text) == auto else text
            self.cfg[key + "_on"] = on.isChecked()
        while True:
            try:
                busy = satpc.opened([on.text() for _, on, _ in self.rows if on.isChecked()])
            except RuntimeError as e:
                QMessageBox.warning(self, self.windowTitle(), str(e))
                return
            if not busy:
                break
            if QMessageBox.warning(self, self.windowTitle(), L(
                    f"Ancora aperto: {', '.join(busy)}.\nChiudilo e premi Riprova.",
                    f"Still running: {', '.join(busy)}.\nClose it and press Retry."),
                    QMessageBox.Retry | QMessageBox.Cancel) != QMessageBox.Retry:
                return
        self.cfg["ext_groups"] = self.groups.isChecked()
        self.accept()


class Main(QMainWindow):
    pc_checked = Signal(str, bool)
    peaks_found = Signal(object)

    def __init__(self, autoload=True):
        super().__init__()
        self.cfg = core.load_config()
        i18n.set_lang(self.cfg["lang"])
        self.sats, self.passes, self.shown, self.selected = [], [], [], None
        self.terrain, self.alerted, self.thread, self.pending = np.zeros(180), set(), None, None
        self.last_load, self.external = 0, False
        self.peaks = []
        self.peaks_found.connect(self.show_peaks)
        self.resize(1500, 900)

        self.title, self.clock, self.next = QLabel(), QLabel(), QLabel("…")
        self.title.setStyleSheet("font-size: 20px; font-weight: 600;")
        self.next.setStyleSheet(f"font-size: 15px; color: {AMBER};")
        self.reload = QPushButton(T("Aggiorna"))
        self.reload.clicked.connect(lambda: self.load(True))
        self.tle = QToolButton()
        self.tle.setText("TLE")
        self.tle.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(self.tle)
        m.addAction(T("Scarica TLE aggiornati"), lambda: self.load(True))
        m.addAction(T("Importa file TLE…"), self.import_tle)
        m.addAction(T("Rimuovi TLE importati"), self.remove_tle)
        if sys.platform == "win32":
            m.addSeparator()
            m.addAction(T("Aggiorna SatPC32 e PstRotator…"), self.update_programs)
            m.addAction(T("Installa le liste IN3AQK…"), lambda: self.update_programs(True))
        self.tle.setMenu(m)
        conf = QPushButton(T("Impostazioni"))
        conf.clicked.connect(self.settings)
        top = QHBoxLayout()
        for w in (self.title, self.next):
            top.addWidget(w)
            top.addSpacing(16)
        top.addStretch()
        self.pdf = QPushButton(T("Stampa PDF"))
        self.pdf.setEnabled(False)
        self.pdf.clicked.connect(self.print_pdf)
        about = QPushButton(T("Info"))
        about.clicked.connect(self.about)
        self.power = QPushButton()
        self.power.clicked.connect(self.wake_pc)
        self.pc_ready, self.pc_off, self.pc_since, self.pc_next, self.pc_busy = False, False, 0, 0, False
        self.pc_checked.connect(self.pc_result)
        for w in (self.clock, self.reload, self.tle, self.pdf, self.power, conf, about):
            top.addWidget(w)

        self.quality = QComboBox()
        self.quality.addItems([T("Tutti i passaggi"), T("Da marginale"), T("Da buono"), T("Solo ottimi")])
        self.quality.setCurrentIndex(2)
        self.kind = QComboBox()
        self.kind.addItems([T("Tutti i tipi")] + [T(x) for x in core.PRIORITY])
        self.kind.addItem(T("Solo U/v"), "uv")
        self.kind.addItem(T("Solo V/u"), "vu")
        self.order = QComboBox()
        self.order.addItems([T("In ordine di orario"), T("In ordine di priorità")])
        self.utc = QCheckBox(T("Orari UTC"))
        self.utc.setChecked(self.cfg["utc"])
        self.utc.toggled.connect(self.toggle_utc)
        filt = QHBoxLayout()
        for w in (self.quality, self.kind, self.order):
            w.currentIndexChanged.connect(self.fill_passes)
            filt.addWidget(w)
        filt.addWidget(self.utc)
        filt.addStretch()

        self.tab_pass = table([T("Fra"), T("Satellite"), T("Modo"), T("Qualità"), T("Inizio"), T("Punta a"),
                               T("El max"), T("Tempo utile")])
        self.tab_pass.horizontalHeader().setStretchLastSection(True)
        self.tab_pass.setToolTip(T("Clic su un passaggio per i dettagli"))
        self.tab_pass.itemSelectionChanged.connect(self.select)
        self.tab_pass.cellClicked.connect(self.open_details)
        pw = QWidget()
        pl = QVBoxLayout(pw)
        pl.addLayout(filt)
        pl.addWidget(self.tab_pass)
        self.tab_act = table(["Satellite", T("Modo"), T("Priorità"), T("Punteggio"), T("Sentito"), "SatNOGS", T("Solo telemetria"),
                              T("Non sentito"), T("Ultimo ascolto"), "Downlink", "Uplink", T("Tono"), T("Età TLE"), T("Con le tue antenne")])
        tabs = QTabWidget()
        tabs.addTab(pw, T("Prossimi passaggi"))
        tabs.addTab(self.tab_act, T("Attività AMSAT"))
        self.tab_freq = table(["Satellite", "Downlink MHz", "Uplink MHz", T("Tono"), T("Modo"), "Baud", T("Invertente"),
                               T("Tuo impianto"), T("Descrizione")])
        self.search = QLineEdit()
        self.search.setPlaceholderText(T("Cerca satellite, modo o frequenza…"))
        self.search.textChanged.connect(self.filter_freq)
        fw = QWidget()
        fl = QVBoxLayout(fw)
        fl.addWidget(self.search)
        fl.addWidget(self.tab_freq)
        tabs.addTab(fw, T("Frequenze"))

        self.everything = QCheckBox(T("Mostra anche i non attivi"))
        self.everything.setToolTip(T("Aggiunge i satelliti non sentiti o con sola telemetria nel periodo"))
        self.everything.toggled.connect(lambda: (self.fill_activity(), self.fill_freq()))
        tabs.setCornerWidget(self.everything)

        self.map, self.polar, self.pano = WorldMap(self), Polar(self), Panorama(self)
        self.details = Details(self)
        self.info, self.track = self.details.info, self.details.track
        low = QTabWidget()
        low.addTab(self.pano, T("Orizzonte 360°"))
        low.addTab(self.polar, T("Vista polare"))
        right = QSplitter(Qt.Vertical)
        right.addWidget(self.map)
        right.addWidget(low)
        right.setSizes([400, 430])
        split = QSplitter()
        split.addWidget(tabs)
        split.addWidget(right)
        split.setSizes([720, 780])
        root = QWidget()
        rl = QVBoxLayout(root)
        rl.addLayout(top)
        rl.addWidget(split, 1)
        credit = QLabel(L(
            "Stato satelliti: AMSAT, https://status.amsat.org (CC BY 4.0) · Orbite: AMSAT, CelesTrak, SatNOGS · "
            "Frequenze: SatNOGS DB · Terreno: Terrain Tiles (AWS) · Monti: © OpenStreetMap · Mappa: Natural Earth",
            "Satellite status data: AMSAT, https://status.amsat.org (CC BY 4.0) · Orbits: AMSAT, CelesTrak, SatNOGS · "
            "Frequencies: SatNOGS DB · Terrain: Terrain Tiles (AWS) · Peaks: © OpenStreetMap · Map: Natural Earth"))
        credit.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
        rl.addWidget(credit)
        self.setCentralWidget(root)

        icon = QIcon(str(core.DATA / "icon.png"))
        self.setWindowIcon(icon)
        self.tray = QSystemTrayIcon(icon, self)
        self.tray.show()
        self.header()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(1000)
        if autoload:
            self.load(self.cfg["tle_start"])

    # --- utilita'
    def hhmm(self, ts, sec=False, day=False):
        d = datetime.fromtimestamp(ts, timezone.utc if self.utc.isChecked() else None)
        return d.strftime(("%d/%m " if day else "") + ("%H:%M:%S" if sec else "%H:%M"))

    def header(self):
        c = self.cfg
        self.setWindowTitle(f"{c['callsign']} · " + L("Passaggi satelliti", "Satellite passes"))
        self.power.setVisible(bool(c["wol_mac"]))
        self.pc_ready, self.pc_off, self.pc_next = False, False, 0
        self.pc_label()
        self.title.setText(f"{c['callsign']}  ·  {c['locator']}  ·  {c['alt']:.0f} m")

    def map_sats(self):
        return core.active(self.cfg, self.sats)

    # --- caricamento
    def load(self, force):
        if self.thread:
            self.pending = force or bool(self.pending)
            return
        self.start(Worker, force, self.loaded, self.load_failed)

    def start(self, kind, force, done, failed):
        self.reload.setEnabled(False)
        self.tle.setEnabled(False)
        self.thread = QThread()
        self.worker = kind(json.loads(json.dumps(self.cfg)), force)
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.status.connect(self.statusBar().showMessage)
        self.worker.done.connect(done)
        self.worker.failed.connect(failed)
        self.thread.start()

    def finish(self):
        self.thread.quit()
        self.thread.wait()
        self.thread = None
        self.last_load = time.time()
        self.reload.setEnabled(True)
        self.tle.setEnabled(True)
        if self.external:
            self.start_external()
        elif self.pending is not None:
            f, self.pending = self.pending, None
            self.load(f)

    def find_peaks(self):
        """Nomi dei monti: arrivano dopo, a parte, perche' i passaggi non devono aspettarli."""
        lat, lon = self.cfg["lat"], self.cfg["lon"]

        def get():
            try:
                self.peaks_found.emit(core.peaks(lat, lon))
            except (OSError, ValueError, RuntimeError):   # senza rete restano senza nome, si riprova al prossimo aggiornamento
                pass
        threading.Thread(target=get, daemon=True).start()

    def show_peaks(self, rows):
        self.peaks = core.visible_peaks(self.cfg, self.terrain, rows)
        self.pano.update()
        self.polar.update()

    def load_failed(self, msg):
        self.statusBar().showMessage(T("Errore: ") + msg)
        if not self.passes:
            self.next.setText(T("Dati non disponibili"))
        self.finish()

    def loaded(self, d):
        self.sats, self.passes, self.terrain = d["sats"], d["passes"], d["terrain"]
        self.find_peaks()
        self.pdf.setEnabled(True)
        self.fill_activity()
        self.fill_freq()
        self.fill_passes()
        ages = [time.time() - s.epoch for s in self.map_sats()]
        msg = L(f"Aggiornato alle {self.hhmm(time.time())} · {len(self.passes)} passaggi calcolati",
                f"Updated at {self.hhmm(time.time())} · {len(self.passes)} passes computed")
        if ages:
            msg += L(f" · TLE: età media {np.mean(ages) / 86400:.1f} giorni",
                     f" · TLE: average age {np.mean(ages) / 86400:.1f} days")
        if d["unmatched"]:
            msg += T(" · senza orbita valida: ") + ", ".join(sorted({u.split('_[')[0] for u in d["unmatched"]}))
        if d["warn"]:
            msg += T(" · ATTENZIONE: ") + "; ".join(d["warn"])
        self.statusBar().showMessage(msg)
        self.finish()

    # --- tabelle
    def fill_activity(self):
        t = self.tab_act
        t.setSortingEnabled(False)
        rows = [(s, m) for s in self.sats for m in s.modes
                if self.everything.isChecked() or s.norad == core.ISS or m["heard"] + m["signals"]]
        rows.sort(key=lambda r: -r[1]["score"])
        t.setRowCount(len(rows))
        for i, (s, m) in enumerate(rows):
            tx = m["tx"]
            last = core.iso(m["last"]) if m["last"] else 0
            if not s.rec:
                can = T("Orbita non disponibile")
            elif not tx:
                can = T("No: fuori da VHF/UHF")
            elif not tx["ul"]:
                can = T("Solo ascolto")
            else:
                can = T("Sì") if core.band(tx["ul"][0]) in ("V", "U") else T("Solo ascolto (uplink fuori banda)")
            age = (time.time() - s.epoch) / 86400 if s.rec else 1e9
            cells = [Cell(s.label), Cell(m["mode"]), Cell(T(core.PRIORITY[m["prio"]]), m["prio"]),
                     Cell(f"{m['score']:.1f}", m["score"], GREEN if m["score"] >= 10 else None),
                     Cell(str(m["heard"]), m["heard"]), Cell(str(m["signals"] or "—"), m["signals"]), Cell(str(m["tlm"]), m["tlm"]),
                     Cell(str(m["nothing"]), m["nothing"]),
                     Cell(self.hhmm(last, day=True) if last else "—", last),
                     Cell(mhz(tx["dl"]) if tx else "—"), Cell(mhz(tx["ul"]) if tx else "—"),
                     Cell(T(tx["tone"]) if tx else ""), Cell(f"{age:.1f} " + L("g", "d") if s.rec else "—", age),
                     Cell(can, color=None if can == T("Sì") else MUTED)]
            for j, c in enumerate(cells):
                t.setItem(i, j, c)
        t.setSortingEnabled(True)
        t.sortByColumn(3, Qt.DescendingOrder)

    def fill_freq(self):
        t = self.tab_freq
        t.setSortingEnabled(False)
        rows = [(s, x) for s in self.sats for x in s.tx if self.everything.isChecked() or s.norad == core.ISS or s.heard]
        rows.sort(key=lambda r: (core.rank(self.cfg, r[0].modes[0]), r[0].name, r[1]["ul"] is None, r[1]["dl"][0]))
        t.setRowCount(len(rows))
        for i, (s, x) in enumerate(rows):
            rx = core.band(x["dl"][0]) in ("V", "U")
            tx = bool(x["ul"]) and core.band(x["ul"][0]) in ("V", "U")
            can = T("Ricezione e trasmissione") if rx and tx else T("Solo ricezione") if rx else T("Ascolto fuori banda antenne")
            cells = [Cell(s.label), Cell(mhz(x["dl"]), x["dl"][0]), Cell(mhz(x["ul"]), x["ul"][0] if x["ul"] else 0),
                     Cell(T(x["tone"]) or "—", color=AMBER if x["tone"] else None), Cell(x["mode"]),
                     Cell(f"{x['baud']:.0f}" if x["baud"] else "—", x["baud"]), Cell(T("sì") if x["invert"] else "—"),
                     Cell(can, color=GREEN if rx and tx else None if rx else MUTED), Cell(x["desc"] or "")]
            for j, c in enumerate(cells):
                t.setItem(i, j, c)
        t.horizontalHeader().setSortIndicator(-1, Qt.AscendingOrder)   # mantiene l'ordine di priorita'
        t.setSortingEnabled(True)
        self.filter_freq()

    def filter_freq(self):
        q, t = self.search.text().strip().lower(), self.tab_freq
        for i in range(t.rowCount()):
            t.setRowHidden(i, q not in " ".join(t.item(i, j).text() for j in range(t.columnCount())).lower())

    def wake_pc(self):
        name = self.cfg["wol_name"] or "PC"
        try:
            core.wake(self.cfg["wol_mac"], self.cfg["wol_addr"])
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, name, L(f"Comando di accensione non inviato: {e}", f"Wake command not sent: {e}"))
            return
        self.pc_since, self.pc_next = time.time(), 0
        self.pc_label()
        self.statusBar().showMessage(L(f"Comando di accensione inviato a {name}: dovrebbe avviarsi entro un minuto",
                                       f"Wake command sent to {name}: it should start within a minute"))

    def notify(self, sound, title, text):
        if self.cfg["sounds"]:
            play(sound)
        self.tray.showMessage(title, text)

    def pc_label(self):
        """Il pulsante mostra lo stato: spento, in avvio, pronto per il desktop remoto."""
        name = self.cfg["wol_name"] or "PC"
        if self.pc_ready:
            text, color = "● " + name + " " + T("pronto"), GREEN
        elif self.pc_since and self.cfg["wol_host"]:
            text, color = f"{name}: " + T("in avvio") + f" {time.time() - self.pc_since:.0f} s", AMBER
        else:
            text, color = T("Accendi") + " " + name, None
        self.power.setText(text)
        self.power.setStyleSheet(f"color: {color};" if color else "")
        self.power.setToolTip(T("Desktop remoto raggiungibile") if self.pc_ready else "")

    def pc_poll(self, now):
        """Prova la porta del desktop remoto in un thread: ogni 3 s durante l'avvio, poi ogni 20 s."""
        host = self.cfg["wol_host"]
        if not self.cfg["wol_mac"] or not host:
            return
        if self.pc_since and not self.pc_ready:
            self.pc_label()
            if now - self.pc_since > 900:
                self.pc_since = 0
                self.pc_label()
                name = self.cfg["wol_name"] or "PC"
                self.statusBar().showMessage(L(f"{name} non è pronto dopo 15 minuti: controlla Wake-on-LAN, IP e desktop remoto",
                                               f"{name} is not ready after 15 minutes: check Wake-on-LAN, IP and remote desktop"))
        if self.pc_busy or now < self.pc_next:
            return
        self.pc_busy = True

        def check():
            ok = core.remote_ready(host)
            try:
                self.pc_checked.emit(host, ok)
            except RuntimeError:        # finestra gia' chiusa
                pass
        threading.Thread(target=check, daemon=True).start()

    def pc_result(self, host, ok):
        self.pc_busy = False
        if host != self.cfg["wol_host"]:
            return
        self.pc_next = time.time() + (3 if self.pc_since and not ok else 20)
        if ok and self.pc_off:          # era spento: acceso da qui o a mano
            name = self.cfg["wol_name"] or "PC"
            text = L("Pronto per il desktop remoto", "Ready for remote desktop")
            took = f" ({time.time() - self.pc_since:.0f} s)" if self.pc_since else ""
            self.statusBar().showMessage(f"{name}: {text}{took}")
            self.notify("pc", name, text)
        if ok:
            self.pc_since = 0
        self.pc_ready, self.pc_off = ok, not ok
        self.pc_label()

    def about(self):
        QMessageBox.about(self, T("Info"), (
            "<h3>in3aqk_sat</h3>"
            + L("Previsione dei passaggi dei satelliti radioamatoriali.<br><br><b>Autore: IN3AQK</b> · © 2026 · licenza MIT",
                "Amateur radio satellite pass prediction.<br><br><b>Author: IN3AQK</b> · © 2026 · MIT license") + "<br>"
            "<a href='https://github.com/in3aqk/in3aqk_sat'>github.com/in3aqk/in3aqk_sat</a><br><br>"
            + L("Stato satelliti: AMSAT, https://status.amsat.org (CC BY 4.0)<br>"
                "Orbite: AMSAT, CelesTrak, SatNOGS<br>Frequenze: SatNOGS DB (CC BY-SA 4.0)<br>"
                "Terreno: Terrain Tiles su AWS · Nomi dei monti: © OpenStreetMap (ODbL)<br>Mappa: Natural Earth<br>Interfaccia: Qt / PySide6 (LGPL v3)",
                "Satellite status data: AMSAT, https://status.amsat.org (CC BY 4.0)<br>"
                "Orbits: AMSAT, CelesTrak, SatNOGS<br>Frequencies: SatNOGS DB (CC BY-SA 4.0)<br>"
                "Terrain: Terrain Tiles on AWS · Peak names: © OpenStreetMap contributors (ODbL)<br>Map: Natural Earth<br>Interface: Qt / PySide6 (LGPL v3)")))

    def fill_passes(self):
        now, q, k = time.time(), self.quality.currentIndex(), self.kind.currentIndex()
        rows = [p for p in self.passes if p.end > now and (p.stars >= q or p.sat.norad == core.ISS) and (
            k == 0 or (core.link(p.mode["tx"]) == self.kind.currentData() if self.kind.currentData() else p.prio == k - 1))]
        if self.order.currentIndex() == 1:
            rows.sort(key=lambda p: (core.rank(self.cfg, p.mode), p.aos))
        old = self.selected and (self.selected.sat.norad, self.selected.tca)
        self.shown = rows
        t = self.tab_pass
        t.blockSignals(True)
        t.setRowCount(len(rows))
        for i, p in enumerate(rows):
            w = p.windows
            first, last = (w[0][0], w[-1][1]) if w else (0, len(p.t) - 1)
            cells = [Cell(countdown(p.t[first] - now)), Cell(p.sat.label, color=RED if p.prio == 0 else None),
                     Cell(p.mode["mode"]), Cell(T(core.STAR_TEXT[p.stars]), color=STAR_COLORS[p.stars]),
                     Cell(self.hhmm(p.t[first], day=True)), Cell(f"{p.az[first]:.0f}° → {p.az[last]:.0f}°"),
                     Cell(f"{p.el[p.imax]:.0f}°"), Cell((f"{p.usable_s / 60:.0f} min" + ("" if round(p.beam_s / 60) == round(p.usable_s / 60) else L(f", {p.beam_s / 60:.0f} nel lobo", f", {p.beam_s / 60:.0f} in beam"))) if w else "—")]
            way = core.link(p.mode["tx"])
            if way and self.cfg["link"] != "any":
                cells[2].setForeground(QColor(GREEN if way == self.cfg["link"] else AMBER))
            if way:
                cells[2].setToolTip(T("Uplink UHF, downlink VHF") if way == "uv" else T("Uplink VHF, downlink UHF"))
            for j, c in enumerate(cells):
                if p.beaten_by and j != 3:
                    c.setForeground(QColor(MUTED))
                t.setItem(i, j, c)
        t.blockSignals(False)
        idx = next((i for i, p in enumerate(rows) if (p.sat.norad, p.tca) == old), None)
        if idx is None and old:      # dopo un ricalcolo il TCA cambia di pochi secondi
            idx = next((i for i, p in enumerate(rows) if p.sat.norad == old[0] and abs(p.tca - old[1]) < 300), None)
        if rows:
            t.selectRow(idx or 0)
            self.select()
        else:
            self.selected = None
            self.details.close()
            self.statusBar().showMessage(T("Nessun passaggio con questi filtri"))
            self.repaint_views()
        self.tick()

    def select(self):
        i = self.tab_pass.currentRow()
        if not 0 <= i < len(self.shown):
            return
        p = self.selected = self.shown[i]
        tx = p.mode["tx"]
        shift = tx["dl"][0] * np.abs(p.rate).max() / core.C_KMS / 1000
        notes = []
        if p.sat.norad == core.ISS and core.iss_note(p.mode):
            notes.append(core.iss_note(p.mode))
        if core.against(self.cfg, p.mode):
            notes.append(T("verso non preferito: un livello di qualità in meno"))
        if p.beaten_by:
            notes.append(T("coincide con ") + p.beaten_by.sat.name)
        if p.sat.norad == 7530 and not p.sun:
            notes.append(T("in ombra: AO-7 spento"))

        def row(name, i):
            return (f"<tr><td><b>{name}</b></td><td>{self.hhmm(p.t[i], True)}</td>"
                    f"<td>az {p.az[i]:.0f}°</td><td>el {p.el[i]:.0f}°</td></tr>")
        marks = [(0, 0, "AOS"), (p.imax, 1, "TCA"), (len(p.t) - 1, 3, "LOS")]
        for a, b in p.windows:
            marks += [(a, 1, T("Utile da")), (b, 2, T("Utile a"))]
        times = "".join(row(name, i) for i, _, name in sorted(marks))
        others = "".join(f"<tr><td>↓ {mhz(t['dl'])}</td><td>↑ {mhz(t['ul'])}</td><td>{T(t['tone'])}</td>"
                         f"<td>{html.escape(t['desc'] or '')}</td></tr>" for t in p.sat.tx if t is not tx)
        lines = [f"<span style='font-size:20px'><b>{html.escape(p.sat.label)}</b></span> · {p.mode['mode']} · "
                 f"<span style='color:{STAR_COLORS[p.stars]}'><b>{T(core.STAR_TEXT[p.stars])}</b></span> · "
                 f"{self.hhmm(p.aos, day=True)[:5]} · NORAD {p.sat.norad}",
                 f"<span style='font-size:16px'><b>↓ {mhz(tx['dl'])}　↑ {mhz(tx['ul'])} MHz</b></span>"
                 + (f"　{T('tono ')}<b>{T(tx['tone'])}</b>" if tx["tone"] else "")
                 + (L("　transponder invertente", "　inverting transponder") if tx["invert"] else ""),
                 f"<table cellpadding='3'>{times}</table>",
                 f"{T('Durata')} {dur(p.los - p.aos)} · Doppler max ±{shift:.1f} kHz · "
                 f"{L('al TCA satellite', 'satellite at TCA')} {L('al sole', 'sunlit') if p.sun else L('in ombra', 'in eclipse')}"]
        if notes:
            lines.append(f"<span style='color:{AMBER}'>{' · '.join(notes)}</span>")
        if others:
            lines.append(f"<b>{L('Altre frequenze', 'Other frequencies')}</b><table cellpadding='2'>{others}</table>")
        self.info.setText("<br>".join(lines))
        self.details.setWindowTitle(f"{p.sat.label} · {self.hhmm(p.aos, day=True)}")
        idx = range(0, len(p.t), 6)
        self.track.setRowCount(len(idx))
        mid = lambda pair: (pair[0] + pair[1]) / 2
        bcn = core.beacon(p.sat, tx)
        for r, i in enumerate(idx):
            up = f"{core.doppler(mid(tx['ul']), p.rate[i], True) / 1e6:.4f}" if tx["ul"] else "—"
            vals = [self.hhmm(p.t[i], True), f"{p.az[i]:.0f}°", f"{p.el[i]:.0f}°", f"{p.rng[i]:.0f}",
                    f"{core.doppler(mid(tx['dl']), p.rate[i]) / 1e6:.4f}", up,
                    f"{core.doppler(mid(bcn['dl']), p.rate[i]) / 1e6:.4f}" if bcn else "—", f"{p.sig[i]:+.0f}",
                    (T("sì") if p.beam[i] else T("fuori lobo")) if p.ok[i] else T("no")]
            for j, v in enumerate(vals):
                self.track.setItem(r, j, Cell(v, color=(GREEN if p.beam[i] else AMBER) if p.ok[i] else MUTED))
        self.show_beacon()
        self.repaint_views()

    def show_beacon(self):
        """Frequenza a cui si riceve il beacon in questo momento; fuori dal passaggio, quella all'AOS o al LOS."""
        p = self.selected
        if not p:
            return
        b, now = core.beacon(p.sat, p.mode["tx"]), time.time()
        if not b:
            self.details.beacon.setText("<b>Beacon</b> · " + L("nessuna frequenza nota", "no known frequency"))
            return
        nominal = sum(b["dl"]) / 2
        real = core.doppler(nominal, float(np.interp(now, p.t, p.rate)))
        when = L("all'AOS", "at AOS") if now < p.aos else L("al LOS", "at LOS") if now > p.los else L("ora", "now")
        text = (f"<b>Beacon</b> {html.escape(b['mode'])} · {L('nominale', 'nominal')} {nominal / 1e6:.4f} · {when} "
                f"<span style='font-size:18px; color:{GREEN}'><b>{real / 1e6:.4f} MHz</b></span> "
                f"(Doppler {(real - nominal) / 1000:+.2f} kHz)")
        if core.dial_offset(b):
            text += f" · {L('sintonia in USB', 'USB dial')} <b>{(real - core.dial_offset(b)) / 1e6:.4f}</b>"
        self.details.beacon.setText(text)

    def open_details(self, *_):
        if self.selected:
            self.details.show()
            self.details.raise_()

    def repaint_views(self):
        for w in (self.map, self.polar, self.pano, self.details.polar):
            w.update()

    # --- orologio e avvisi
    def tick(self):
        now = time.time()
        self.pc_poll(now)
        self.clock.setText(datetime.now().strftime(T("%H:%M:%S locale  ·  "))
                           + datetime.now(timezone.utc).strftime("%H:%M:%S UTC  "))
        for i, p in enumerate(self.shown):
            it = self.tab_pass.item(i, 0)
            if it:
                it.setText(countdown((p.t[p.windows[0][0]] if p.windows else p.aos) - now))
        if any(p.end <= now for p in self.shown):       # i passaggi finiti spariscono dall'elenco
            self.fill_passes()
            return
        good = [p for p in self.passes if p.stars >= self.cfg["alert_stars"] and p.windows and not p.beaten_by]
        nxt = next((p for p in sorted(good, key=lambda p: p.t[p.windows[0][0]])
                    if p.t[p.windows[-1][1]] > now), None)
        if nxt:
            a = nxt.windows[0][0]
            self.next.setText(f"{L('Prossimo', 'Next')}: {nxt.sat.label} {nxt.mode['mode']} · {countdown(nxt.t[a] - now)} · "
                              f"{L('punta a', 'point to')} {nxt.az[a]:.0f}°")
        elif self.passes:
            self.next.setText(T("Nessun passaggio consigliato nel periodo"))
        for p in good:
            a = p.windows[0][0]
            left, key = p.t[a] - now, (p.sat.norad, round(p.tca / 600))
            if 0 < left <= self.cfg["lead_min"] * 60 and key not in self.alerted:
                self.alerted |= {key, (key[0], key[1] - 1), (key[0], key[1] + 1)}
                self.notify(
                    "soon", f"{p.sat.label} {p.mode['mode']} {L('fra', 'in')} {countdown(left)}",
                    L(f"Dalle {self.hhmm(p.t[a])}, punta a {p.az[a]:.0f}°, el max {p.el[p.imax]:.0f}°\n",
                      f"From {self.hhmm(p.t[a])}, point to {p.az[a]:.0f}°, max el {p.el[p.imax]:.0f}°\n") +
                    f"↓ {mhz(p.mode['tx']['dl'])}  ↑ {mhz(p.mode['tx']['ul'])}")
            if -60 < left <= 0 and key + ("start",) not in self.alerted:      # adesso e' ricevibile
                self.alerted |= {(key[0], key[1] + d, "start") for d in (-1, 0, 1)}
                self.notify("sat", f"{p.sat.label} {p.mode['mode']} · " + L("ricevibile ora", "workable now"),
                            L(f"Punta a {p.az[a]:.0f}°, per {p.usable_s / 60:.0f} min\n",
                              f"Point to {p.az[a]:.0f}°, for {p.usable_s / 60:.0f} min\n") +
                            f"↓ {mhz(p.mode['tx']['dl'])}  ↑ {mhz(p.mode['tx']['ul'])}")
        if self.details.isVisible():
            self.show_beacon()
        if int(now) % 5 == 0:
            self.repaint_views()
        if now - self.last_load > 1800 and not self.thread and self.last_load:
            self.load(False)

    # --- comandi
    def toggle_utc(self, on):
        self.cfg["utc"] = on
        core.save_config(self.cfg)
        self.fill_activity()
        self.fill_passes()

    def settings(self):
        d = Settings(self.cfg, self)
        if d.exec():
            changed = d.cfg["lang"] != self.cfg["lang"]
            self.cfg = d.cfg
            core.save_config(self.cfg)
            if changed:               # la finestra si ricrea nella nuova lingua
                i18n.set_lang(self.cfg["lang"])
                self.successor = QApplication.instance().main = Main()
                self.successor.setGeometry(self.geometry())
                self.successor.show()
                self.close()
                return
            self.header()
            self.load(False)

    def print_pdf(self):
        d = PrintDialog([s for s in sorted(self.sats, key=lambda s: (core.rank(self.cfg, s.modes[0]), -s.score)) if s.rec is not None and s.modes[0]["usable"]
                         and (self.everything.isChecked() or s.norad == core.ISS or s.heard)], self.map_sats(), self.cfg.get("pdf"), self)
        if not d.exec():
            return
        c = self.cfg["pdf"] = d.choices()
        core.save_config(self.cfg)
        day = datetime.now().strftime("%Y-%m-%d")
        folder = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
        name, _ = QFileDialog.getSaveFileName(
            self, T("Salva PDF"), f"{folder}/{L('passaggi', 'passes')}_{self.cfg['callsign'].replace('/', '-')}_{day}.pdf", "PDF (*.pdf)")
        if not name:
            return
        try:
            n = report.write_pdf(name, self.cfg, d.chosen(), self.terrain, c["first"], c["days"], c["quality"],
                                 c["clashes"], self.utc.isChecked(), c["parts"], (c["h0"], c["h1"]))
        except OSError as e:
            QMessageBox.warning(self, "PDF", L(f"PDF non creato: {e}", f"PDF not created: {e}"))
            return
        self.statusBar().showMessage(L(f"PDF creato con {n} passaggi: {name}", f"PDF created with {n} passes: {name}"))
        QDesktopServices.openUrl(QUrl.fromLocalFile(name))

    def import_tle(self):
        name, _ = QFileDialog.getOpenFileName(self, T("Importa TLE"), "", T("TLE (*.txt *.tle);;Tutti i file (*)"))
        if not name:
            return
        try:
            text = open(name, encoding="utf8", errors="replace").read()
            n = len(core.parse_tle(text))
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "TLE", L(f"File non leggibile: {e}", f"Cannot read the file: {e}"))
            return
        if not n:
            QMessageBox.warning(self, "TLE", T("Nessun TLE valido nel file."))
            return
        core.CACHE.mkdir(exist_ok=True)
        core.USER_TLE.write_text(text, encoding="utf8")
        QMessageBox.information(self, "TLE", L(
            f"{n} satelliti importati. Per ognuno viene usata l'orbita più recente tra il file e le fonti in rete.",
            f"{n} satellites imported. For each one the most recent orbit is used, from the file or the network."))
        self.load(False)

    def remove_tle(self):
        core.USER_TLE.unlink(missing_ok=True)
        self.load(False)

    def update_programs(self, install=False):
        d = Programs(self.cfg, self, install)
        if d.exec():
            self.cfg = d.cfg
            core.save_config(self.cfg)
            self.external = "install" if install else "update"
            if not self.thread:           # altrimenti parte alla fine del caricamento in corso
                self.start_external()

    def start_external(self):
        what, self.external = self.external, False
        self.start(Updater, what, self.programs_done, self.programs_failed)

    def programs_done(self, result):
        notes, warn = result
        self.pending = bool(self.pending)      # le orbite appena scaricate servono anche qui
        self.finish()
        text = "\n".join(notes + ([""] + ["⚠ " + w for w in warn] if warn else []))
        (QMessageBox.warning if warn else QMessageBox.information)(self, T("Aggiorna SatPC32 e PstRotator"), text)

    def programs_failed(self, msg):
        self.statusBar().showMessage(T("Errore: ") + msg)
        self.finish()
        QMessageBox.warning(self, T("Aggiorna SatPC32 e PstRotator"), T("Errore: ") + msg)

    def closeEvent(self, e):
        self.external, self.pending = False, None
        self.timer.stop()
        self.details.close()
        self.tray.hide()
        if self.thread:
            self.thread.quit()
            self.thread.wait(30000)
        e.accept()


def selftest(app):
    """Verifica senza rete del pacchetto installabile: grafica, dati inclusi e calcolo orbitale."""
    win = Main(autoload=False)
    win.show()
    app.processEvents()
    assert not win.grab().isNull()
    l1 = "1 25544U 98067A   20029.54791435  .00001264  00000-0  29621-4 0  9993"
    l2 = "2 25544  51.6434 339.6100 0007417  35.2888  90.2770 15.49180547210000"
    rec = core.Satrec.twoline2rv(l1, l2)
    _, alt = core.subpoint(rec, [1580300000.0])[1:]
    assert 400 < alt[0] < 440, alt
    (nid, _, copy, _), = core.parse_tle(satpc.tle("ISS", core.ISS, rec))      # TLE scritto per PstRotator
    assert nid == core.ISS and abs(core.subpoint(copy, [1580300000.0])[2][0] - alt[0]) < .01
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        iss = core.Sat(core.ISS, "ISS", rec)
        tx = {"dl": (437800000, 437800000), "ul": None, "tone": "", "invert": False, "baud": 0, "mode": "FM", "desc": ""}
        iss.modes = [{"mode": "FM", "tx": tx, "usable": True, "score": 1, "prio": 0,
                      "heard": 1, "signals": 0, "tlm": 0, "nothing": 0, "last": ""}]
        iss.tx = [tx]
        pdf = core.Path(tmp) / "prova.pdf"
        report.write_pdf(pdf, win.cfg, [iss], np.zeros(180), min_stars=0)
        assert pdf.read_bytes().startswith(b"%PDF")
    lists = satpc.STATION / "SatPC32"
    known = satpc.frequencies(satpc.read(lists / "Doppler.SQF"))
    assert known and all(n in known for n in satpc.members(lists, "Sat", satpc.group_list(lists)))
    from PIL import Image  # noqa: F401  serve al profilo dei monti
    win.close()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setDesktopFileName("in3aqk_sat")     # su Linux collega la finestra alla sua icona
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    if "--selftest" in sys.argv:
        selftest(app)
        sys.exit(0)
    app.main = w = Main()
    w.show()
    sys.exit(app.exec())
