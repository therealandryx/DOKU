"""Compila Giri.cs col compilatore che c'è già in ogni Windows. Lo chiama crea_pacchetto.py."""
import os
import subprocess
from pathlib import Path

QUI = Path(__file__).resolve().parent
CSC = Path(os.environ["WINDIR"]) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"


def crea(dove):
    dove.mkdir(parents=True, exist_ok=True)
    subprocess.run([str(CSC), "/nologo", "/target:winexe", "/platform:x64", "/optimize+", "/warnaserror+", "/codepage:65001",
                    f"/out:{dove / 'DOKU-giri.exe'}", str(QUI / "Giri.cs")], check=True)
