"""Solo per sviluppo: compila e firma telefono/DOKU.apk. Serve Android Studio.   python telefono/crea.py
La firma sta FUORI dal repository, in ../../firma-apk/ : senza quella non si può aggiornare l'app sui telefoni, e non va pubblicata mai.
Quando l'app cambia, alza versionCode in AndroidManifest.xml e APP in telefono.py allo stesso numero."""
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

QUI = Path(__file__).resolve().parent
sys.path.insert(0, str(QUI.parent))
JAVA = Path(r"C:\Program Files\Android\Android Studio\jbr\bin")
SDK = Path(os.environ["LOCALAPPDATA"]) / "Android" / "Sdk"
BT = sorted((SDK / "build-tools").glob("*"))[-1]
AN = sorted((SDK / "platforms").glob("android-*"))[-1] / "android.jar"
FIRMA = QUI.parent.parent / "firma-apk"


def schermata():
    """La pagina dell'app: gli effetti e le scene sono quelli della finestra di DOKU, presi da lì."""
    import json

    import musica
    h = (QUI.parent / "ui" / "index.html").read_text("utf-8")
    fx = h[h.index("const uno = (() => {"):h.index("/* ---- collegamento col programma")]
    segno = re.search(r'<path fill-rule="evenodd" d="([^"]+)"', h)[1]
    return ((QUI / "schermata.html").read_text("utf-8").replace("@SEGNO@", segno).replace("@EFFETTI@", fx)
            .replace("@MUSICA@", json.dumps([[k, v[0]] for k, v in musica.EFFETTI.items()], ensure_ascii=False)))


def icona(cartella):
    h = (QUI.parent / "ui" / "index.html").read_text("utf-8")
    segno = re.search(r'<path fill-rule="evenodd" d="([^"]+)"', h)[1]
    (cartella / "drawable").mkdir(parents=True)
    (cartella / "mipmap-anydpi-v26").mkdir()
    (cartella / "values").mkdir()
    (cartella / "drawable" / "segno.xml").write_text('<vector xmlns:android="http://schemas.android.com/apk/res/android" android:width="108dp" android:height="108dp" android:viewportWidth="1900" android:viewportHeight="1900">'
                                                      f'<group android:translateX="450" android:translateY="450"><path android:fillColor="#ff2a3e" android:fillType="evenOdd" android:pathData="{segno}"/></group></vector>', "utf-8")
    (cartella / "mipmap-anydpi-v26" / "icona.xml").write_text('<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android"><background android:drawable="@color/muro"/><foreground android:drawable="@drawable/segno"/><monochrome android:drawable="@drawable/segno"/></adaptive-icon>', "utf-8")
    (cartella / "values" / "colori.xml").write_text('<resources><color name="muro">#0c1212</color></resources>', "utf-8")


def va(*c, **k):
    r = subprocess.run([str(x) for x in c], capture_output=True, text=True, **k)
    if r.returncode:
        sys.exit((r.stdout + r.stderr)[-3000:])
    return r.stdout


def firma():
    if not (FIRMA / "doku.jks").exists():
        FIRMA.mkdir(exist_ok=True)
        (FIRMA / "parola.txt").write_text(secrets.token_urlsafe(24))
        va(JAVA / "keytool.exe", "-genkeypair", "-keystore", FIRMA / "doku.jks", "-storetype", "PKCS12", "-alias", "doku", "-keyalg", "RSA", "-keysize", "3072", "-validity", "18250",
           "-dname", "CN=DOKU", "-storepass:file", FIRMA / "parola.txt")
    return FIRMA / "doku.jks", FIRMA / "parola.txt"


def crea(dove, prova=False):
    env = {**os.environ, "JAVA_HOME": str(JAVA.parent)}
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        (t / "assets").mkdir()
        (t / "assets" / "index.html").write_text(schermata(), "utf-8")
        icona(t / "res")
        man = (QUI / "AndroidManifest.xml").read_text("utf-8")
        if prova:                                        # solo per l'emulatore: un ntfy finto sul PC, senza https
            man = man.replace('usesCleartextTraffic="false"', 'usesCleartextTraffic="true" android:debuggable="true"')
        (t / "AndroidManifest.xml").write_text(man, "utf-8")
        va(BT / "aapt2.exe", "compile", "--dir", t / "res", "-o", t / "res.zip")
        va(BT / "aapt2.exe", "link", "-o", t / "a.apk", "-I", AN, "--manifest", t / "AndroidManifest.xml", "-A", t / "assets", "--java", t / "gen", t / "res.zip")
        va(JAVA / "javac.exe", "-encoding", "utf-8", "-source", "11", "-target", "11", "-Xlint:-options", "-cp", AN, "-d", t / "c", QUI / "Filo.java", QUI / "App.java")
        va(JAVA / "java.exe", "-cp", BT / "lib" / "d8.jar", "com.android.tools.r8.D8", "--release", "--min-api", "28", "--lib", AN, "--output", t, *(t / "c").rglob("*.class"))
        import zipfile
        with zipfile.ZipFile(t / "a.apk", "a", zipfile.ZIP_DEFLATED) as z:
            z.write(t / "classes.dex", "classes.dex")
        va(BT / "zipalign.exe", "-f", "4", t / "a.apk", t / "b.apk")
        ks, p = firma()
        va(JAVA / "java.exe", "-jar", BT / "lib" / "apksigner.jar", "sign", "--ks", ks, "--ks-pass", f"file:{p}", "--ks-key-alias", "doku", "--v4-signing-enabled", "false", "--out", t / "c.apk", t / "b.apk")
        va(JAVA / "java.exe", "-jar", BT / "lib" / "apksigner.jar", "verify", t / "c.apk", env=env)
        shutil.copy2(t / "c.apk", dove)
    print("fatto", dove, Path(dove).stat().st_size)


if __name__ == "__main__":
    crea(Path(sys.argv[2]) if len(sys.argv) > 2 else QUI / "DOKU.apk", "--prova" in sys.argv)
