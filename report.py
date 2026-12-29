"""Stampa in PDF dei passaggi dei giorni successivi (A4 orizzontale, una sezione per giorno)."""
import time
from datetime import datetime, timedelta, timezone

from PySide6.QtCore import QMarginsF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPageLayout, QPageSize, QPainter, QPdfWriter

import core
from i18n import L, T

DAYS_EN = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
             "November", "December"]
DAYS = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]
MONTHS = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre",
          "ottobre", "novembre", "dicembre"]
COLORS = ["#777777", "#9a6700", "#0b57a4", "#14713a"]
# parti stampabili a scelta: chiave -> etichetta
PARTS = {"useful": "Tratto utile", "freq": "Frequenze downlink e uplink", "tone": "Tono (CTCSS)",
         "doppler": "Doppler massimo", "notes": "Note", "table": "Tabella finale con tutte le frequenze dei satelliti"}


def day_starts(first_offset, days, utc):
    """Mezzanotti (timestamp) dei giorni richiesti piu' quella finale, corrette anche al cambio dell'ora."""
    today = datetime.now(timezone.utc if utc else None).date()
    out = []
    for i in range(days + 1):
        d = today + timedelta(days=first_offset + i)
        out.append(datetime(d.year, d.month, d.day, tzinfo=timezone.utc if utc else None).timestamp())
    return out


def mhz(pair):
    if not pair:
        return "—"
    a, b = (x / 1e6 for x in pair)
    return f"{a:.3f}" + (f"–{b:.3f}" if b != a else "")


class Printer:
    """Impagina tabelle su A4 orizzontale senza mai spezzare una riga."""
    FOOT, PAD = 30, 7

    def __init__(self, path, cfg):
        self.out = QPdfWriter(str(path))
        self.out.setResolution(144)
        self.out.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Landscape,
                                           QMarginsF(9, 9, 9, 9), QPageLayout.Millimeter))
        self.out.setTitle(f"{cfg['callsign']} " + L("passaggi satelliti", "satellite passes"))
        self.out.setCreator("in3aqk_sat")
        self.p = QPainter(self.out)
        if not self.p.isActive():
            raise OSError(T("impossibile scrivere il file PDF"))
        self.w, self.h = self.out.width(), self.out.height() - self.FOOT
        self.y, self.page = 0, 1
        self.made = datetime.now().strftime("%d/%m/%Y %H:%M")

    def font(self, size=7.5, bold=False):
        f = QFont("Helvetica")
        f.setPointSizeF(size)
        f.setBold(bold)
        return f

    def text(self, rect, value, size=7.5, bold=False, color="#111111", flags=Qt.AlignLeft | Qt.AlignVCenter):
        self.p.setFont(self.font(size, bold))
        self.p.setPen(QColor(color))
        self.p.drawText(rect, int(flags), value)

    def line(self, value, size=7.5, bold=False, height=22, color="#111111"):
        if self.y + height > self.h:
            self.new_page()
        self.text(QRectF(0, self.y, self.w, height), value, size, bold, color)
        self.y += height

    def footer(self):
        r = QRectF(0, self.h + 6, self.w, self.FOOT - 6)
        self.text(r, f"in3aqk_sat · {self.made} · " + L(
            "satelliti: AMSAT, https://status.amsat.org (CC BY 4.0) · frequenze: SatNOGS DB (CC BY-SA 4.0)",
            "Satellite status data: AMSAT, https://status.amsat.org (CC BY 4.0) · "
            "frequencies: SatNOGS DB (CC BY-SA 4.0)"), 6.5, color="#555555")
        self.text(r, f"{L('pagina', 'page')} {self.page}", 6.5, color="#555555", flags=Qt.AlignRight | Qt.AlignVCenter)

    def new_page(self):
        self.footer()
        self.out.newPage()
        self.page += 1
        self.y = 0

    def table(self, head, rows):
        """rows: elenco di (celle, grigio); una cella e' testo oppure (testo, colore, grassetto)."""
        fm = {b: QFontMetricsF(self.font(bold=b), self.out) for b in (False, True)}

        def norm(c):
            return c if isinstance(c, tuple) else (c, None, False)
        widths = [max([fm[True].horizontalAdvance(h)] + [fm[norm(r[i])[2]].horizontalAdvance(norm(r[i])[0])
                                                         for r, _ in rows]) + 2 * self.PAD for i, h in enumerate(head)]
        spare = self.w - sum(widths[:-1])
        widths[-1] = max(min(widths[-1], spare), 120)      # l'ultima colonna va a capo se serve
        k = min(1.0, self.w / sum(widths))
        widths = [x * k for x in widths]

        def draw(cells, height, fill, grey=False, bold=False):
            self.p.fillRect(QRectF(0, self.y, sum(widths), height), QColor(fill))
            x = 0
            for c, wd in zip(cells, widths):
                t, color, b = norm(c)
                self.text(QRectF(x + self.PAD, self.y, wd - self.PAD, height), t, bold=b or bold,
                          color=color or ("#777777" if grey else "#111111"),
                          flags=Qt.AlignLeft | Qt.AlignVCenter | Qt.TextWordWrap)
                x += wd
            self.y += height
        if self.y + 44 > self.h:
            self.new_page()
        draw(head, 22, "#dde4ec", bold=True)
        for n, (cells, grey) in enumerate(rows):
            need = max(fm[norm(c)[2]].boundingRect(QRectF(0, 0, wd - self.PAD, 999), int(Qt.TextWordWrap),
                                                   norm(c)[0]).height() for c, wd in zip(cells, widths))
            height = max(20, need + 6)
            if self.y + height > self.h:
                self.new_page()
                draw(head, 22, "#dde4ec", bold=True)
            draw(cells, height, "#f4f6f9" if n % 2 else "#ffffff", grey)

    def close(self):
        self.footer()
        self.p.end()


def pass_row(p, parts, hm):
    tx, w, notes = p.mode["tx"], p.windows, []
    if p.sat.norad == core.ISS:
        notes.append(T("equipaggio 145.800"))
        if core.iss_note(p.mode):
            notes.append(core.iss_note(p.mode))
    if p.sat.norad == 7530 and not p.sun:
        notes.append(T("in ombra: spento"))
    if len(w) > 1:
        notes.append(T("con interruzione"))
    if p.beaten_by:
        notes.append(T("coincide con ") + p.beaten_by.sat.name)
    length = int(p.los - p.aos)
    row = [(p.sat.label, None, True), p.mode["mode"], (T(core.STAR_TEXT[p.stars]), COLORS[p.stars], True),
           hm(p.aos), f"{p.az[0]:.0f}°", hm(p.tca), f"{p.el[p.imax]:.0f}°", f"{p.az[p.imax]:.0f}°",
           hm(p.los), f"{p.az[-1]:.0f}°", f"{length // 60}:{length % 60:02d}"]
    if "useful" in parts:
        for i in ((w[0][0], w[-1][1]) if w else (None, None)):
            row.append("—" if i is None else (f"{hm(p.t[i], True)} {L('a', 'at')} {p.az[i]:.0f}°", None, True))
    if "freq" in parts:
        row += [mhz(tx["dl"]), mhz(tx["ul"])]
    if "tone" in parts:
        row.append(T(tx["tone"]).split(" (")[0] or "—")
    if "doppler" in parts:
        row.append(f"±{tx['dl'][0] * abs(p.rate).max() / core.C_KMS / 1000:.1f} kHz")
    if "notes" in parts:
        row.append("; ".join(notes))
    return row


def pass_head(parts):
    h = ["Satellite", T("Modo"), T("Qualità"), "AOS", "Az", "TCA", T("El max"), "Az", "LOS", "Az", T("Durata")]
    h += [T("Utile da"), T("Utile a")] if "useful" in parts else []
    h += ["Downlink", "Uplink"] if "freq" in parts else []
    h += [n for k, n in (("tone", T("Tono")), ("doppler", "Doppler"), ("notes", T("Note"))) if k in parts]
    return h


def write_pdf(path, cfg, sats, terrain, first_offset=1, days=3, min_stars=2, clashes=False, utc=False,
              parts=tuple(PARTS), hours=(0, 24)):
    """Crea il PDF con i satelliti indicati e restituisce il numero di passaggi stampati."""
    tz = timezone.utc if utc else None

    def hm(t, sec=False):
        return datetime.fromtimestamp(t, tz).strftime("%H:%M:%S" if sec else "%H:%M")

    def in_hours(p):
        h, (a, b) = datetime.fromtimestamp(p.aos, tz).hour, hours
        return a <= h < b if a < b else h >= a or h < b       # fascia anche a cavallo di mezzanotte
    starts = day_starts(first_offset, days, utc)
    passes = core.find_passes(cfg, sats, terrain, starts[0], (starts[-1] - starts[0]) / 3600 + 1)
    passes = [p for p in passes if starts[0] <= p.aos < starts[-1] and (p.stars >= min_stars or p.sat.norad == core.ISS) and in_hours(p)
              and p.end > time.time()          # mai stampare passaggi gia' finiti
              and (clashes or not p.beaten_by)]
    pr = Printer(path, cfg)
    pr.line(f"{cfg['callsign']} · " + L("passaggi satelliti", "satellite passes"), 13, True, 34)
    pr.line(f"{cfg['locator']} · {cfg['lat']:.4f}, {cfg['lon']:.4f} · {cfg['alt']:.0f} m · "
            + (L("orari UTC", "UTC times") if utc else L("orari locali", "local times"))
            + (f" · AOS {hours[0]:02d}:00–{hours[1]:02d}:00" if hours != (0, 24) else "")
            + (T(" · in grigio chi coincide con un passaggio più importante") if clashes else ""), color="#555555")
    for n, (a, b) in enumerate(zip(starts, starts[1:])):
        d = datetime.fromtimestamp(a, tz)
        rows = [(pass_row(p, parts, hm), bool(p.beaten_by)) for p in passes if a <= p.aos < b]
        if n and pr.y + 34 + 22 + 20 * len(rows) > pr.h:      # un giorno nuovo inizia su pagina nuova se non ci sta
            pr.new_page()
        pr.line(L(f"{DAYS[d.weekday()].capitalize()} {d.day} {MONTHS[d.month - 1]} {d.year} · {len(rows)} passaggi",
                  f"{DAYS_EN[d.weekday()]} {d.day} {MONTHS_EN[d.month - 1]} {d.year} · {len(rows)} passes"),
                10, True, 34)
        if rows:
            pr.table(pass_head(parts), rows)
        else:
            pr.line(T("Nessun passaggio con questi criteri."))
    if "table" in parts:
        pr.new_page()
        pr.line(T("Frequenze dei satelliti (MHz)"), 10, True, 34)
        shown = {p.sat.norad for p in passes}
        rows = [([(s.label, None, True), mhz(x["dl"]), mhz(x["ul"]), T(x["tone"]) or "—", x["mode"],
                  f"{x['baud']:.0f}" if x["baud"] else "—", T("sì") if x["invert"] else "—", x["desc"] or ""], False)
                for s in sorted(sats, key=lambda s: (core.rank(cfg, s.modes[0]), s.name)) if s.norad in shown
                for x in sorted(s.tx, key=lambda x: (x["ul"] is None, x["dl"][0]))]
        if rows:
            pr.table(["Satellite", "Downlink", "Uplink", T("Tono"), T("Modo"), "Baud", T("Invertente"), T("Descrizione")], rows)
    pr.close()
    return len(passes)
