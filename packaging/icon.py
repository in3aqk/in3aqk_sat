"""Disegna l'icona e la salva in tutti i formati. Si rilancia solo se si cambia il disegno."""
import sys
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"


def poly(p, color, *pts):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color) if isinstance(color, str) else color)
    p.drawPolygon(QPolygonF([QPointF(*q) for q in pts]))


def scene(p, w, h):
    """Paesaggio su una tela larga w e alta h; il disegno principale occupa i 1000 punti in basso."""
    sky = QLinearGradient(0, 0, 0, h)
    for k, c in ((0, "#071330"), (.55, "#15478c"), (1, "#3d8fd1")):
        sky.setColorAt(k, QColor(c))
    p.fillRect(QRectF(0, 0, w, h), sky)
    p.translate((w - 1000) / 2, h - 1000)
    p.setPen(QPen(QColor("#ffb52e"), 26, Qt.SolidLine, Qt.RoundCap))
    p.setBrush(Qt.NoBrush)
    orbit = QPainterPath(QPointF(-260, 640))
    orbit.cubicTo(150, 130, 640, 60, 1260, 330)
    p.drawPath(orbit)
    beam = QLinearGradient(480, 800, 640, 230)
    beam.setColorAt(0, QColor(80, 235, 130, 235))
    beam.setColorAt(1, QColor(80, 235, 130, 50))
    p.setPen(Qt.NoPen)
    p.setBrush(beam)
    p.drawPolygon(QPolygonF([QPointF(480, 830), QPointF(525, 235), QPointF(775, 275)]))
    # monti: dietro, davanti e neve
    poly(p, "#2c4a6e", (-300, 1000), (-300, 560), (-130, 480), (60, 640), (250, 1000))
    poly(p, "#2c4a6e", (760, 1000), (960, 520), (1130, 430), (1300, 600), (1300, 1000))
    poly(p, "#16263d", (-300, 1000), (-120, 760), (190, 430), (330, 640), (480, 850), (560, 1000))
    poly(p, "#1b2f4b", (400, 1000), (480, 850), (640, 690), (830, 480), (1010, 700), (1300, 880), (1300, 1000))
    poly(p, "#f4f8fc", (190, 430), (276, 560), (222, 545), (185, 600), (142, 550), (70, 558))
    poly(p, "#f4f8fc", (830, 480), (926, 598), (868, 580), (826, 640), (786, 590), (727, 594))
    # satellite
    p.translate(650, 205)
    p.rotate(24)
    p.setPen(QPen(QColor("#eaf2fb"), 20))
    p.drawLine(-120, 0, 120, 0)
    for x in (-245, 95):
        p.setPen(QPen(QColor("#eaf2fb"), 14))
        p.setBrush(QColor("#2f7de0"))
        p.drawRoundedRect(QRectF(x, -62, 150, 124), 10, 10)
        p.drawLine(QPointF(x + 75, -62), QPointF(x + 75, 62))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#ffffff"))
    p.drawRoundedRect(QRectF(-68, -78, 136, 156), 22, 22)
    p.setBrush(QColor("#e4483f"))
    p.drawEllipse(QPointF(0, 0), 30, 30)


def render(w, h, scale=1.0, radius=0, margin=0):
    img = QImage(w, h, QImage.Format_RGBA8888)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    if radius:
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(margin, margin, w - 2 * margin, h - 2 * margin), radius, radius)
        p.setClipPath(clip)
    p.translate(margin, margin)
    p.scale(scale, scale)
    scene(p, (w - 2 * margin) / scale, (h - 2 * margin) / scale)
    p.end()
    return Image.frombytes("RGBA", (w, h), bytes(img.constBits()), "raw", "RGBA", img.bytesPerLine())


def main():
    app = QGuiApplication(sys.argv)  # noqa: F841
    big = render(2048, 2048, 2.048, 440)
    big.resize((512, 512), Image.LANCZOS).save(DATA / "icon.png", optimize=True)
    big.resize((256, 256), Image.LANCZOS).save(HERE / "icon.ico", sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])
    mac = render(2048, 2048, 1.648, 370, 200).resize((1024, 1024), Image.LANCZOS)
    mac.save(HERE / "icon.icns")
    # immagini della procedura guidata di Windows
    render(984, 1884, .984).convert("RGB").resize((328, 628), Image.LANCZOS).save(HERE / "wizard.bmp")
    white = Image.new("RGBA", big.size, "white")
    Image.alpha_composite(white, big).convert("RGB").resize((110, 110), Image.LANCZOS).save(HERE / "wizard-small.bmp")


main()
