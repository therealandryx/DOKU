"""Solo per sviluppo: prova la lettura dei giri su un chip finto."""
import subprocess
import tempfile
from pathlib import Path

import crea

with tempfile.TemporaryDirectory() as t:
    crea.crea(Path(t))
    segno = (crea.QUI.parent / "permesso.py").read_text("utf-8").split('LETTORE = b"')[1].split('"')[0]
    assert segno.encode() in (Path(t) / "DOKU-giri.exe").read_bytes(), "segno diverso da permesso.py"
    subprocess.run([str(crea.CSC), "/nologo", "/main:Prova", "/platform:x64", "/warnaserror+", "/codepage:65001", f"/out:{t}\\p.exe", str(crea.QUI / "Giri.cs"), str(crea.QUI / "Prova.cs")], check=True)
    subprocess.run([f"{t}\\p.exe"], check=True)
