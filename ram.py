"""La RAM: perché non si trova, e il rapporto da mandare ad Andrea quando manca una luce."""
import ctypes
import json
import os
import re
import subprocess
import winreg
from ctypes import wintypes as w
from pathlib import Path

import bolt
import msi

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


def pezzi():
    """I pezzi del PC che possono avere luci: [{"pezzo", "nome"}]. Le schede video finte e quelle dentro al processore no."""
    p = [{"pezzo": "madre", "nome": n} for n in _cim("Win32_BaseBoard", "Manufacturer", "Product") if n]
    for r in _cim("Win32_VideoController", "PNPDeviceID", "Name"):
        id, _, nome = r.partition(" ")
        if id.upper().startswith("PCI") and not re.search(r"Radeon\(TM\) Graphics|Intel\(R\) (UHD|HD|Iris|Graphics)", nome):
            p.append({"pezzo": "gpu", "nome": ("MSI " if "1462&REV" in id.upper() else "") + nome})
    m = moduli()
    if m:
        p.append({"pezzo": "ram", "nome": m[0], "senza_luci": all(x.split()[-1].upper().startswith("CMK") for x in m if x)})
    return p


def _usb():
    """Codici dei dispositivi USB (senza numeri di serie): servono per aggiungere quelli che OpenRGB non conosce."""
    visti = {}
    for r in _cim("Win32_PnPEntity", "DeviceID", "Name"):
        t = re.match(r"USB\\VID_(\w{4})&PID_(\w{4})\S*\s*(.*)", r)
        if t:
            visti.setdefault(f"{t[1]}:{t[2]}", t[3])
    return [f"  {k} {v}" for k, v in sorted(visti.items())]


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
                "se non basta, premi Manda il rapporto.")
    return ("Il driver funziona ma nessuna RAM con luci ha risposto. Chiudi iCUE e gli altri programmi LED, spegni del tutto il PC, "
            "riaccendilo e riprova. Se non basta, premi Manda il rapporto.")


def rapporto(stato, versione, guida=(), schermo=(), strisce=(), giochi=()):
    luci = [f"  {l['nome']} ({l['tipo']}, {l['led']} LED{'' if l['attiva'] else ', spenta'})" for l in stato["luci"]]
    log = registro()
    utili = [r for r in log.splitlines() if re.search(r"PawnIO|I2C interface|Registering RGB|DRAM|\[Error|\[Warning|Commit|Detection completed", r) and "NetworkServer" not in r]
    gpu, mouse = msi.scheda(), bolt.righe()
    t = "\n".join([f"DOKU {versione}, amministratore: {'sì' if stato['admin'] else 'no'}, PawnIO: {'manca' if manca_pawnio() else 'installato'}",
                   "Scheda madre: " + "; ".join(_cim("Win32_BaseBoard", "Manufacturer", "Product")),
                   "Processore: " + "; ".join(_cim("Win32_Processor", "Name")),
                   "Scheda video: " + "; ".join(re.sub(r"\\(VEN\S+?)?(\\\S+)? ", r" \1 ", x + " ").strip() for x in _cim("Win32_VideoController", "PNPDeviceID", "Name")),
                   "RAM: " + "; ".join(moduli()), "Altri programmi LED: " + (", ".join(stato["disturbi"]) or "nessuno"),
                   "Avviso: " + (stato["avviso"] or "nessuno"), "Luci:", *(luci or ["  nessuna"]), *(["Controllo guidato:", *(f"  {x}" for x in guida)] if guida else []),
                   *(["Scheda MSI:", *gpu.righe()] if gpu else []), *(["Mouse Fnatic BOLT:", *mouse] if mouse else []), *(["Strisce Tuya:", *strisce] if strisce else []), *(["Schermo del dissipatore:", *schermo] if schermo else []), *(["Giochi:", *giochi] if giochi else []), "USB:", *_usb(), "Registro di OpenRGB:", *utili[:150]])
    return re.sub(r"(?i)([a-z]:[\\/]users[\\/])[^\\/\s]+", r"\1...", t)      # il nome utente di Windows non serve


def apri_discord():
    """Apre i messaggi privati di Discord. Destinatario e messaggio li mette l'utente: Discord non permette ai programmi di scrivere al posto suo."""
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "discord"))
        base = "discord://-"
    except OSError:                                      # niente app: si apre nel browser
        base = "https://discord.com"
    try:
        os.startfile(f"{base}/channels/@me")
        return True
    except OSError:
        return False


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
