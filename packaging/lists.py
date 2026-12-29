"""Copia in data/station le liste di SatPC32 e PstRotator di questo PC. Si rilancia per aggiornare quelle distribuite.
Solo frequenze, nomi, gruppi e preferiti: mai impostazioni, porte, licenze o percorsi."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import core      # noqa: E402
import satpc     # noqa: E402

for folder, title, names in zip(satpc.find(core.load_config()), ("SatPC32", "PstRotator"), (
        lambda d: ["Doppler.SQF", "AmsatNames.txt", *(f"{g}.Sat" for g in satpc.group_list(d) if g in satpc.GROUPS)],
        lambda d: ["Doppler.sqf", *(f"Satellites{i}.txt" for i in satpc.PST_GROUPS)])):
    if not folder:
        sys.exit(f"{title} non trovato")
    out = satpc.STATION / title
    out.mkdir(parents=True, exist_ok=True)
    for old in out.iterdir():
        old.unlink()
    for n in names(folder):
        (out / n).write_bytes((folder / n).read_bytes())
    if title == "SatPC32":
        text = "\r\n".join(g for g in satpc.group_list(folder) if g in satpc.GROUPS) + "\r\n"
        (out / "SatFiles.SQF").write_bytes(text.encode("latin1"))
    print(title, *sorted(x.name for x in out.iterdir()), sep="\n  ")
