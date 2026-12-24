"""Crea ../DOKU.zip: la cartella pronta da mandare, senza Python da installare.
Uso: python crea_pacchetto.py [versione] [dove]   (di solito lo fa GitHub: .github/workflows/pubblica.yml)"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

QUI = Path(__file__).resolve().parent
VERSIONE = int(sys.argv[1]) if len(sys.argv) > 1 else 0          # 0 = di prova
DOVE = Path(sys.argv[2] if len(sys.argv) > 2 else QUI).resolve()
RUNTIME = ("msvcp140", "msvcp140_1", "msvcp140_2", "msvcp140_codecvt_ids", "vcruntime140", "vcruntime140_1")

with tempfile.TemporaryDirectory() as t:
    t = Path(t)
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--log-level", "WARN", "--windowed", "--name", "DOKU",
                    "--icon", str(QUI / "icona.ico"), "--add-data", f"{QUI / 'ui' / 'index.html'};ui", "--add-data", f"{QUI / 'icona.ico'};.",
                    "--add-data", f"{QUI / 'novita.json'};.",
                    "--collect-data", "soundcard", "--hidden-import", "soundcard",
                    "--exclude-module", "PIL", "--exclude-module", "cv2", "--exclude-module", "tkinter",
                    "--distpath", str(t / "dist"), "--workpath", str(t / "work"), "--specpath", str(t), str(QUI / "doku.py")], check=True, cwd=t)
    d = t / "dist" / "DOKU"
    shutil.copytree(QUI / "OpenRGB", d / "OpenRGB")
    for f in RUNTIME:                                    # librerie Microsoft Visual C++: su un PC pulito possono mancare
        shutil.copy2(Path(r"C:\Windows\System32") / f"{f}.dll", d / "OpenRGB")
    shutil.copy2(QUI / "DOKU.exe.config", d)
    shutil.copytree(QUI / "licenze", d / "licenze")
    (d / "versione.txt").write_text(str(VERSIONE), "utf-8")
    (d / "LEGGIMI.txt").write_text((QUI / "LEGGIMI.txt").read_text("utf-8"), "utf-8-sig")
    print(shutil.make_archive(str(DOVE / "DOKU"), "zip", t / "dist", "DOKU"))
