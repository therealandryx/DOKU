"""La RAM si comanda solo da amministratore. Per non chiedere il permesso a ogni avvio, lo si chiede una volta:
DOKU si riapre da amministratore (--ram-installa), copia OpenRGB in Programmi e crea un'attività di Windows che lo avvia.
La copia sta in Programmi perché lì può scrivere solo un amministratore: nessun altro programma può cambiarla e farla
partire coi permessi alti. L'attività non ha orari: parte solo quando la chiama DOKU."""
import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes as w
from pathlib import Path
from xml.sax.saxutils import escape

NASCOSTO = 0x08000000
NOME = "DOKU-OpenRGB"
CASA = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "DOKU"
EXE = CASA / "OpenRGB" / "OpenRGB.exe"
GIRI = "DOKU-Giri"                                       # il lettore dei giri del dissipatore, vedi giri.py
EXE_GIRI = CASA / "Giri" / "DOKU-giri.exe"
LETTORE = b"DOKU-LETTORE-2"                              # lo stesso scritto in lettore/Giri.cs: si alza solo quando cambia il lettore
ARGOMENTI = "--server --noautoconnect --loglevel 5"


def _sch(*a):
    return subprocess.run(["schtasks", *a], capture_output=True, creationflags=NASCOSTO).returncode == 0


def pronto():
    return EXE.is_file() and _sch("/query", "/tn", NOME)


def avvia():
    return EXE.is_file() and _sch("/run", "/tn", NOME)


def ferma():
    _sch("/end", "/tn", NOME)


class _Info(ctypes.Structure):
    _fields_ = [("cbSize", w.DWORD), ("fMask", w.ULONG), ("hwnd", w.HWND), ("lpVerb", w.LPCWSTR), ("lpFile", w.LPCWSTR),
                ("lpParameters", w.LPCWSTR), ("lpDirectory", w.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", w.HINSTANCE),
                ("lpIDList", ctypes.c_void_p), ("lpClass", w.LPCWSTR), ("hkeyClass", w.HKEY), ("dwHotKey", w.DWORD),
                ("hIcon", w.HANDLE), ("hProcess", w.HANDLE)]


def elevato(file, parametri, attesa=90):
    """Lancia un programma da amministratore (Windows chiede il permesso) e aspetta. Restituisce il codice d'uscita, None = permesso negato."""
    i = _Info(fMask=0x40, lpVerb="runas", lpFile=str(file), lpParameters=parametri, nShow=0)
    i.cbSize = ctypes.sizeof(i)
    k = ctypes.WinDLL("kernel32")
    k.WaitForSingleObject.argtypes, k.CloseHandle.argtypes = [w.HANDLE, w.DWORD], [w.HANDLE]
    k.GetExitCodeProcess.argtypes = [w.HANDLE, ctypes.POINTER(w.DWORD)]
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(i)) or not i.hProcess:
        return None
    rc = w.DWORD(1)
    k.WaitForSingleObject(i.hProcess, attesa * 1000)
    k.GetExitCodeProcess(i.hProcess, ctypes.byref(rc))
    k.CloseHandle(i.hProcess)
    return rc.value


def _sid():
    """L'utente che usa DOKU: se il permesso lo dà un altro amministratore, l'attività deve restare di chi lo usa."""
    r = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"], capture_output=True, text=True, errors="replace", creationflags=NASCOSTO).stdout
    return r.strip().rsplit(",", 1)[-1].strip('"')


def _io(cosa):
    if getattr(sys, "frozen", False):
        return elevato(sys.executable, f"{cosa} {_sid()}")
    return elevato(sys.executable, f'"{Path(__file__).resolve().parent / "doku.py"}" {cosa} {_sid()}')


def chiedi():
    return _io("--ram-installa") == 0


def togli():
    return _io("--ram-togli") == 0


def giri_pronto():
    return EXE_GIRI.is_file() and _sch("/query", "/tn", GIRI)


def giri_vecchio():
    """Il lettore installato è di prima: per cambiarlo serve di nuovo il permesso di Windows. Guarda il segno, non il file: ogni pacchetto lo ricompila."""
    try:
        return LETTORE not in EXE_GIRI.read_bytes()
    except OSError:
        return False


def giri_avvia():
    return EXE_GIRI.is_file() and _sch("/run", "/tn", GIRI)


def giri_chiedi():
    return _io("--giri-installa") == 0


# ---------- da amministratore ----------
def xml(sid, exe, livello="HighestAvailable", argomenti=ARGOMENTI, cosa="Avvia OpenRGB per le luci della RAM."):
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>{escape(cosa)} Lo chiama DOKU quando si apre.</Description></RegistrationInfo>
  <Principals><Principal id="Author"><UserId>{escape(sid)}</UserId><LogonType>InteractiveToken</LogonType><RunLevel>{livello}</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>5</Priority>
  </Settings>
  <Actions Context="Author"><Exec><Command>{escape(str(exe))}</Command><Arguments>{argomenti}</Arguments><WorkingDirectory>{escape(str(Path(exe).parent))}</WorkingDirectory></Exec></Actions>
</Task>"""


def crea_attivita(nome, testo):
    f = Path(tempfile.mkdtemp()) / "attivita.xml"
    f.write_text(testo, "utf-16")
    ok = _sch("/create", "/tn", nome, "/xml", str(f), "/f")
    shutil.rmtree(f.parent, ignore_errors=True)
    return ok


def _spegni_openrgb():
    subprocess.run(["taskkill", "/F", "/IM", "OpenRGB.exe"], capture_output=True, creationflags=NASCOSTO)
    time.sleep(1)


def installa(sid, origine):
    _spegni_openrgb()                                    # anche quello rimasto da un tentativo precedente
    shutil.rmtree(EXE.parent, ignore_errors=True)
    shutil.copytree(origine, EXE.parent, dirs_exist_ok=True)
    return crea_attivita(NOME, xml(sid, EXE))


def giri_installa(sid, app):
    """app: la cartella di DOKU, da cui si copiano il lettore e il modulo firmato di PawnIO."""
    subprocess.run(["taskkill", "/F", "/IM", EXE_GIRI.name], capture_output=True, creationflags=NASCOSTO)
    time.sleep(0.5)
    EXE_GIRI.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(app / "lettore" / EXE_GIRI.name, EXE_GIRI)
    shutil.copy2(app / "OpenRGB" / "LpcIO.bin", EXE_GIRI.parent)
    return crea_attivita(GIRI, xml(sid, EXE_GIRI, argomenti="", cosa="Legge i giri del dissipatore."))


def disinstalla():
    _spegni_openrgb()
    _sch("/delete", "/tn", NOME, "/f")
    shutil.rmtree(EXE.parent, ignore_errors=True)        # non tutta CASA: c'è anche il lettore dei giri
    return not EXE.exists()
