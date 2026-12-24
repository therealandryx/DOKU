"""La finestra senza la barra del titolo di Windows.

La cornice resta quella vera: tolgo solo la fascia in alto (WM_NCCALCSIZE), quindi ombra, angoli tondi,
ridimensionamento, aggancio ai bordi e Win+frecce funzionano come in ogni altra finestra.
Si trascina da dove la pagina ha "app-region: drag" (lo gestisce WebView2: doppio clic ingrandisce,
tasto destro apre il menu della finestra)."""
import ctypes
from ctypes import wintypes as w

user32, comctl32 = ctypes.windll.user32, ctypes.windll.comctl32

WM_WINDOWPOSCHANGED, WM_NCDESTROY, WM_NCCALCSIZE, WM_SYSCOMMAND = 0x0047, 0x0082, 0x0083, 0x0112
SC = {"min": 0xF020, "max": 0xF030, "ripristina": 0xF120, "chiudi": 0xF060, "bordo": 0xF003}   # bordo = ridimensiona dall'alto
LRESULT = ctypes.c_ssize_t
SUBCLASS = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM, ctypes.c_size_t, ctypes.c_size_t)

comctl32.SetWindowSubclass.argtypes = [w.HWND, SUBCLASS, ctypes.c_size_t, ctypes.c_size_t]
comctl32.RemoveWindowSubclass.argtypes = [w.HWND, SUBCLASS, ctypes.c_size_t]
comctl32.DefSubclassProc.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
comctl32.DefSubclassProc.restype = LRESULT
user32.IsZoomed.argtypes = user32.IsIconic.argtypes = [w.HWND]
user32.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
user32.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
user32.SetWindowPos.argtypes = [w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.UINT]


def _bordo(hwnd):
    """Quanto sporge dallo schermo una finestra ingrandita (bordo + imbottitura, alla scala del suo monitor)."""
    dpi = user32.GetDpiForWindow(w.HWND(hwnd))
    return user32.GetSystemMetricsForDpi(33, dpi) + user32.GetSystemMetricsForDpi(92, dpi)


def _misure(hwnd):
    r = w.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.right - r.left, r.bottom - r.top


_dentro = False


@SUBCLASS
def _proc(hwnd, msg, wp, lp, _id, _dati):
    if msg == WM_NCCALCSIZE and wp:
        r = ctypes.cast(lp, ctypes.POINTER(w.RECT))[0]
        alto = r.top
        comctl32.DefSubclassProc(hwnd, msg, wp, lp)
        r.top = alto + (_bordo(hwnd) if user32.IsZoomed(hwnd) else 0)
        return 0
    global _dentro
    if msg == WM_WINDOWPOSCHANGED and not _dentro:
        # tornando da ingrandita o da icona WinForms riaggiunge l'altezza della barra che non c'è più
        # (31 px ogni volta): rimetto la misura decisa da Windows
        _dentro = True
        try:
            prima = _misure(hwnd)
            res = comctl32.DefSubclassProc(hwnd, msg, wp, lp)
            if _misure(hwnd) != prima and not user32.IsIconic(hwnd) and not user32.IsZoomed(hwnd):
                user32.SetWindowPos(hwnd, None, 0, 0, *prima, 0x0016)
            return res
        finally:
            _dentro = False
    if msg == WM_NCDESTROY:
        comctl32.RemoveWindowSubclass(hwnd, _proc, 1)
    return comctl32.DefSubclassProc(hwnd, msg, wp, lp)


def prepara():
    """Prima di webview.start(): accende "app-region: drag" (vale dalla prima pagina caricata)."""
    from webview.platforms import edgechromium
    vecchia = edgechromium.EdgeChrome.load_url

    def load_url(self, url):
        try:
            self.webview.CoreWebView2.Settings.IsNonClientRegionSupportEnabled = True
        except Exception as e:      # WebView2 vecchio: si usa lo stesso, ma non si trascina
            print("app-region non disponibile:", e)
        vecchia(self, url)
    edgechromium.EdgeChrome.load_url = load_url


def togli_barra(win):
    """Da collegare a win.events.before_show: gira sul thread della finestra, prima che si veda."""
    hwnd = win.native.Handle.ToInt64()
    comctl32.SetWindowSubclass(hwnd, _proc, 1, 0)
    user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x0037)     # ricalcola la cornice, ferma dov'è


def comando(win, cosa):
    """min / max (avanti e indietro) / chiudi / bordo, con le animazioni di Windows."""
    hwnd = win.native.Handle.ToInt64()
    if cosa == "max" and user32.IsZoomed(hwnd):
        cosa = "ripristina"
    if cosa in SC:
        if cosa == "bordo":
            user32.ReleaseCapture()
        user32.PostMessageW(hwnd, WM_SYSCOMMAND, SC[cosa], 0)
