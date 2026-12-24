"""I programmi che si riprendono i LED: li trova e, se l'utente vuole, li chiude (servizi di Windows compresi)."""
import csv
import ctypes
import subprocess
import time
from ctypes import wintypes as w

NASCOSTO = 0x08000000        # CREATE_NO_WINDOW
VENTOLE = "gestisce anche ventole e temperature"
MACRO = "gestisce anche tasti e macro"
# nome da mostrare -> (cos'altro smette di fare se lo chiudi, processi)
PROGRAMMI = {
    "Corsair iCUE": (f"{VENTOLE}, tasti e macro", ["iCUE.exe", "iCUEDevicePluginHost.exe", "Corsair.Service.exe"]),
    "Razer Synapse e Chroma": (MACRO, ["RazerAppEngine.exe", "Razer Synapse 3.exe", "Razer Synapse Service.exe",
                                       "Razer Synapse Service Process.exe", "RzSDKServer.exe", "RzSDKService.exe",
                                       "RzChromaStreamServer.exe"]),
    "Logitech G HUB": (MACRO, ["lghub.exe", "lghub_agent.exe", "lghub_system_tray.exe", "lghub_updater.exe", "LCore.exe"]),
    "ASUS Armoury Crate e Aura": (VENTOLE, ["ArmouryCrate.exe", "ArmouryCrate.Service.exe", "ArmouryCrate.UserSessionHelper.exe",
                                            "LightingService.exe"]),
    "MSI Center e Mystic Light": (VENTOLE, ["MSI Center.exe", "MSI.CentralServer.exe", "LEDKeeper2.exe", "Mystic_Light_Service.exe"]),
    "Gigabyte Control Center": (VENTOLE, ["GCC.exe", "RGBFusion.exe"]),
    "ASRock Polychrome": ("", ["AsrPolychromeRGB.exe"]),
    "NZXT CAM": (VENTOLE, ["NZXT CAM.exe"]),
    "Lian Li L-Connect": (VENTOLE, ["L-Connect 3.exe", "L-Connect-Service.exe"]),
    "SteelSeries GG": ("se usi Sonar, si ferma anche l'audio di Sonar", ["SteelSeriesGG.exe", "SteelSeriesGGClient.exe",
                                                                         "SteelSeriesEngine.exe"]),
    "HyperX NGENUITY": (MACRO, ["NGenuity2.exe", "NGenuity2Helper.exe"]),
    "Cooler Master MasterPlus": (VENTOLE, ["MasterPlusApp.exe"]),
    "Thermaltake TT RGB Plus": (VENTOLE, ["TT RGB Plus.exe"]),
    "SignalRGB": ("", ["SignalRgb.exe", "SignalRgbLauncher.exe"]),
    "Govee Desktop": ("", ["GoveeDesktop.exe"]),
    "Philips Hue Sync": ("", ["Hue Sync.exe", "HueSync.exe"]),
    "Nanoleaf Desktop": ("", ["Nanoleaf Desktop.exe"]),
    "Artemis": ("", ["Artemis.UI.Windows.exe"]),
    "LedFx": ("", ["LedFx.exe"]),
    "Hyperion": ("", ["hyperiond.exe"]),
    "Prismatik": ("", ["Prismatik.exe"]),
    "Un altro OpenRGB": ("DOKU apre subito il suo", ["OpenRGB.exe"]),
}

# restano accesi anche a programma chiuso: da soli non contano, ma vanno fermati perché lo riaprono
AL_SEGUITO = {"lghub_updater.exe"}


def _attivi():
    """{processo in minuscolo: {pid}}"""
    out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace",
                         creationflags=NASCOSTO).stdout
    att = {}
    for r in csv.reader(out.splitlines()):
        if len(r) > 1 and r[1].isdigit():
            att.setdefault(r[0].lower(), set()).add(int(r[1]))
    return att


def aperti(miei=()):
    """{nome: processi aperti}. miei = pid di DOKU da non contare; None = l'OpenRGB aperto è di DOKU."""
    att, trovati = _attivi(), {}
    for nome, (_, exe) in PROGRAMMI.items():
        if miei is None and "OpenRGB.exe" in exe:
            continue
        vivi = [e for e in exe if att.get(e.lower(), set()) - set(miei or ())]
        if set(vivi) - AL_SEGUITO:
            trovati[nome] = vivi
    return trovati


def chiudi(nomi, miei=()):
    """Prima con le buone, poi di forza, infine col permesso di Windows. Restituisce i nomi ancora aperti."""
    def restano():
        return {n: e for n, e in aperti(miei).items() if n in nomi}

    for forza in ([], ["/F"]):
        att = _attivi()
        pid = {p for exe in restano().values() for e in exe for p in att.get(e.lower(), ())} - set(miei or ())
        if pid:
            subprocess.run(["taskkill", *forza, *(x for p in pid for x in ("/PID", str(p)))], capture_output=True, creationflags=NASCOSTO)
            time.sleep(1.5 if forza else 0.7)            # alcuni si riaprono da soli: guardo dopo un attimo
    r = restano()
    if r:
        _da_amministratore([e.removesuffix(".exe") for exe in r.values() for e in exe])
        time.sleep(1.5)
        r = restano()
    return sorted(r)


class _Info(ctypes.Structure):
    _fields_ = [("cbSize", w.DWORD), ("fMask", w.ULONG), ("hwnd", w.HWND), ("lpVerb", w.LPCWSTR), ("lpFile", w.LPCWSTR),
                ("lpParameters", w.LPCWSTR), ("lpDirectory", w.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", w.HINSTANCE),
                ("lpIDList", ctypes.c_void_p), ("lpClass", w.LPCWSTR), ("hkeyClass", w.HKEY), ("dwHotKey", w.DWORD),
                ("hIcon", w.HANDLE), ("hProcess", w.HANDLE)]


def comando(exe):
    """Ferma i servizi che girano in quei processi (altrimenti Windows li riapre), poi i processi. Non li disattiva."""
    n = ",".join(f"'{e}'" for e in exe)                  # nomi presi solo da PROGRAMMI
    return (f"$p=@(Get-Process -Name {n} -EA 0).Id;"
            "Get-CimInstance Win32_Service|?{$_.ProcessId -and $p -contains $_.ProcessId}|%{Stop-Service $_.Name -Force -EA 0};"
            f"Stop-Process -Name {n} -Force -EA 0")


def _da_amministratore(exe):
    i = _Info(fMask=0x40, lpVerb="runas", lpFile="powershell.exe", lpParameters=f'-NoProfile -Command "{comando(exe)}"', nShow=0)
    i.cbSize = ctypes.sizeof(i)
    k = ctypes.windll.kernel32
    k.WaitForSingleObject.argtypes, k.CloseHandle.argtypes = [w.HANDLE, w.DWORD], [w.HANDLE]
    if ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(i)) and i.hProcess:
        k.WaitForSingleObject(i.hProcess, 40000)
        k.CloseHandle(i.hProcess)
