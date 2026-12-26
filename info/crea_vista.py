"""Solo per sviluppo: compila info/doku_vista.jar, il programmino che mostra immagini dal vivo sul dissipatore. Serve Android Studio.   python info/crea_vista.py"""
import os
import subprocess
import tempfile
from pathlib import Path

QUI = Path(__file__).resolve().parent
JAVA = Path(r"C:\Program Files\Android\Android Studio\jbr\bin")
SDK = Path(os.environ["LOCALAPPDATA"]) / "Android" / "Sdk"

with tempfile.TemporaryDirectory() as t:
    t = Path(t)
    an = next((SDK / "platforms").glob("android-*")) / "android.jar"
    subprocess.run([JAVA / "javac.exe", "-encoding", "utf-8", "-source", "11", "-target", "11", "-Xlint:-options", "-cp", an, "-d", t / "c", QUI / "Vista.java"], check=True)
    d8 = sorted((SDK / "build-tools").glob("*/lib/d8.jar"))[-1]
    subprocess.run([JAVA / "java.exe", "-cp", d8, "com.android.tools.r8.D8", "--release", "--min-api", "33", "--lib", an, "--output", QUI / "doku_vista.jar", *(t / "c").glob("*.class")], check=True)
print("fatto", (QUI / "doku_vista.jar").stat().st_size)
