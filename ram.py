"""La RAM: perché non si trova, e il rapporto da mandare ad Andrea quando manca una luce."""
import ctypes
import json
import os
import re
import subprocess
import winreg
from ctypes import wintypes as w
from pathlib import Path

NASCOSTO = 0x08000000
REGISTRI = Path(os.environ["APPDATA"]) / "OpenRGB" / "logs"


def _cim(classe, *campi):
    cmd = f"[Console]::OutputEncoding=[Text.Encoding]::UTF8;ConvertTo-Json @(Get-CimInstance {classe}|Select-Object {','.join(campi)}) -Compress"
    try:
        r = json.loads(subprocess.run(["powershell.exe", "-NoProfile", "-Command", cmd], capture_output=True, encoding="utf-8",
                                      errors="replace", timeout=20, creationflags=NASCOSTO).stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []
    return [" ".join(str(x.get(c) or "").strip() for c in campi).strip() for x in r]


def moduli():
    return _cim("Win32_PhysicalMemory", "Manufacturer", "PartNumber")


def registro():
    try:
        return max(REGISTRI.glob("OpenRGB_*.log"), key=lambda f: f.stat().st_mtime).read_text("utf-8", errors="replace")
    except (OSError, ValueError):
        return ""


def manca_pawnio():
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services\PawnIO"))
        return False
    except OSError:
        return True


def perche(mod, senza_driver, log):
    """Perché, anche col permesso di amministratore, la RAM non è uscita."""
    codici = [m.split()[-1] for m in mod if m]
    if codici and all(c.upper().startswith("CMK") for c in codici):
        return f"Le tue RAM sono Corsair {codici[0]}: i codici che iniziano con CMK sono della versione senza luci (quella RGB inizia con CMH)."
    if senza_driver:
        return "Per la RAM serve anche PawnIO, un driver gratuito: installalo da pawnio.eu, poi premi di nuovo il tasto della RAM."
    if "PawnIO SMBus" not in log:
        return ("PawnIO è installato ma non riesce a parlare con la scheda madre. Riavvia il PC e riprova; "
                "se non basta, premi Copia il rapporto e mandalo ad Andrea.")
    return ("Il driver funziona ma nessuna RAM con luci ha risposto. Chiudi iCUE e gli altri programmi LED, spegni del tutto il PC, "
            "riaccendilo e riprova. Se non basta, premi Copia il rapporto e mandalo ad Andrea.")


def rapporto(stato, versione):
    luci = [f"  {l['nome']} ({l['tipo']}, {l['led']} LED{'' if l['attiva'] else ', spenta'})" for l in stato["luci"]]
    log = registro()
    utili = [r for r in log.splitlines() if re.search(r"PawnIO|I2C interface|Registering RGB|DRAM|\[Error|\[Warning|Commit|Detection completed", r) and "NetworkServer" not in r]
    t = "\n".join([f"DOKU {versione}, amministratore: {'sì' if stato['admin'] else 'no'}, PawnIO: {'manca' if manca_pawnio() else 'installato'}",
                   "Scheda madre: " + "; ".join(_cim("Win32_BaseBoard", "Manufacturer", "Product")),
                   "Processore: " + "; ".join(_cim("Win32_Processor", "Name")),
                   "Scheda video: " + "; ".join(_cim("Win32_VideoController", "Name")),
                   "RAM: " + "; ".join(moduli()), "Altri programmi LED: " + (", ".join(stato["disturbi"]) or "nessuno"),
                   "Avviso: " + (stato["avviso"] or "nessuno"), "Luci:", *(luci or ["  nessuna"]), "Registro di OpenRGB:", *utili[:150]])
    return re.sub(r"(?i)([a-z]:[\\/]users[\\/])[^\\/\s]+", r"\1...", t)      # il nome utente di Windows non serve


def copia(testo):
    """Mette il testo negli appunti di Windows. (Dalla pagina non si può: il permesso del clic scade dopo pochi secondi.)"""
    u, k = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    k.GlobalAlloc.restype, k.GlobalAlloc.argtypes = w.HGLOBAL, [w.UINT, ctypes.c_size_t]
    k.GlobalLock.restype, k.GlobalLock.argtypes = w.LPVOID, [w.HGLOBAL]
    k.GlobalUnlock.argtypes, u.SetClipboardData.argtypes, u.SetClipboardData.restype = [w.HGLOBAL], [w.UINT, w.HANDLE], w.HANDLE
    b = testo.replace("\n", "\r\n").encode("utf-16-le") + b"\0\0"
    if not u.OpenClipboard(None):
        return False
    try:
        u.EmptyClipboard()
        h = k.GlobalAlloc(2, len(b))
        ctypes.memmove(k.GlobalLock(h), b, len(b))
        k.GlobalUnlock(h)
        return bool(u.SetClipboardData(13, h))           # testo Unicode
    finally:
        u.CloseClipboard()
