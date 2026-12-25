"""Solo per sviluppo: compila info/doku_info.jar, il programmino che scrive le info di CS2 sul dissipatore.
Serve Android Studio, e fonttools. Il carattere è Black Ops One (licenza OFL): ne prende solo i contorni.   python info/crea_info.py BlackOpsOne-Regular.ttf"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont

QUI = Path(__file__).resolve().parent
JAVA = Path(r"C:\Program Files\Android\Android Studio\jbr\bin")
SDK = Path(os.environ["LOCALAPPDATA"]) / "Android" / "Sdk"


class Penna(BasePen):
    def __init__(self, g, k):
        super().__init__(g)
        self.v, self.k = [], k

    def p(self, o, *pp):
        self.v += [o] + [str(round(a * self.k * s)) for x, y in pp for a, s in ((x, 1), (y, -1))]

    def _moveTo(self, a): self.p("M", a)
    def _lineTo(self, a): self.p("L", a)
    def _qCurveToOne(self, a, b): self.p("Q", a, b)
    def _closePath(self): self.p("Z")


f = TTFont(sys.argv[1])
g, m, k = f.getGlyphSet(), f.getBestCmap(), 1000 / f["head"].unitsPerEm
righe = []
for x in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 /:.-!+":
    p = Penna(g, k)
    g[m[ord(x)]].draw(p)
    righe.append(" ".join([str(ord(x)), str(round(g[m[ord(x)]].width * k)), *p.v]))
with tempfile.TemporaryDirectory() as t:
    t = Path(t)
    (t / "Lettere.java").write_text("class Lettere { static final String[] TUTTE = {\n" + ",\n".join(f'"{r}"' for r in righe) + "}; }", "utf-8")
    an = next((SDK / "platforms").glob("android-*")) / "android.jar"
    subprocess.run([JAVA / "javac.exe", "-encoding", "utf-8", "-source", "11", "-target", "11", "-Xlint:-options", "-cp", an, "-d", t / "c", QUI / "Info.java", t / "Lettere.java"], check=True)
    d8 = sorted((SDK / "build-tools").glob("*/lib/d8.jar"))[-1]
    subprocess.run([JAVA / "java.exe", "-cp", d8, "com.android.tools.r8.D8", "--release", "--min-api", "33", "--lib", an, "--output", QUI / "doku_info.jar", *(t / "c").glob("*.class")], check=True)
print("fatto", (QUI / "doku_info.jar").stat().st_size)
