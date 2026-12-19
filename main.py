import os
import sys
import json
import ctypes
import winreg
import winsound
import threading
import subprocess
from ctypes import wintypes
import psutil
import webview
import pystray
from pystray import MenuItem as TrayItem
from PIL import Image
import logging
from logging.handlers import RotatingFileHandler
from datetime import datetime

APP_VERSION = "2.0"

# ================= Paths =================
# When frozen (onefile exe), bundled files live in sys._MEIPASS (temp dir).
# User data (config, log) must sit next to the exe, not in the temp dir.
if getattr(sys, "frozen", False):
    RESOURCE_DIR = sys._MEIPASS
    DATA_DIR     = os.path.dirname(sys.executable)
else:
    RESOURCE_DIR = os.path.dirname(os.path.abspath(__file__))
    DATA_DIR     = RESOURCE_DIR

UI_DIR       = os.path.join(RESOURCE_DIR, "ui")
INDEX_HTML   = os.path.join(UI_DIR, "index.html")
ALERT_HTML   = os.path.join(UI_DIR, "alert.html")
CONFIG_FILE  = os.path.join(DATA_DIR, "config.json")
HISTORY_FILE = os.path.join(DATA_DIR, "battery_history.json")

# ================= Strings (i18n) =================
# Single source of truth: the frontend renders whatever it gets from here.
STRINGS = {
    "ar": {
        "title":           "تنبيه البطارية",
        "low_title":       "بطارية منخفضة",
        "low_msg":         "البطارية {percent}%\nوصّل الشاحن",
        "high_title":      "بطارية ممتلئة",
        "high_msg":        "البطارية {percent}%\nافصل الشاحن",
        "saver_label":     "تفعيل موفر طاقة Windows",
        "sound_label":     "صوت التنبيه",
        "startup_label":   "التشغيل مع بدء Windows",
        "low_label":       "الحد الأدنى %",
        "high_label":      "الحد الأعلى %",
        "interval_label":  "فترة الفحص",
        "save_btn":        "حفظ",
        "settings_saved":  "تم حفظ الإعدادات",
        "invalid_input":   "خطأ في الإدخال",
        "validation_msg":  "يجب: 0 ≤ الأدنى < الأعلى ≤ 100",
        "plugged":         "متصل بالشاحن",
        "unplugged":       "غير متصل",
        "time_left":       "{time} متبقي",
        "time_unknown":    "وقت غير محدد",
        "time_charging":   "جارٍ الشحن...",
        "lang_btn":        "English",
        "theme_to_dark":   "داكن",
        "theme_to_light":  "فاتح",
        "history_btn":     "السجل",
        "history_title":   "تاريخ استهلاك البطارية",
        "no_history":      "لا توجد بيانات بعد.\nشغّل التطبيق لفترة أطول.",
        "battery_pct":     "البطارية: {percent}%",
        "low_line":        "الحد الأدنى",
        "high_line":       "الحد الأعلى",
        "tray_settings":   "الإعدادات",
        "tray_exit":       "خروج",
    },
    "en": {
        "title":           "Battery Alert",
        "low_title":       "Low Battery",
        "low_msg":         "Battery at {percent}%\nPlease plug in the charger",
        "high_title":      "Battery Full",
        "high_msg":        "Battery at {percent}%\nUnplug the charger",
        "saver_label":     "Enable Windows Battery Saver",
        "sound_label":     "Alert Sound",
        "startup_label":   "Start with Windows",
        "low_label":       "Low Battery %",
        "high_label":      "High Battery %",
        "interval_label":  "Check Interval",
        "save_btn":        "Save",
        "settings_saved":  "Settings saved",
        "invalid_input":   "Invalid Input",
        "validation_msg":  "Must be: 0 ≤ Low < High ≤ 100",
        "plugged":         "Plugged In",
        "unplugged":       "Unplugged",
        "time_left":       "{time} remaining",
        "time_unknown":    "Unknown",
        "time_charging":   "Charging...",
        "lang_btn":        "عربي",
        "theme_to_dark":   "Dark",
        "theme_to_light":  "Light",
        "history_btn":     "History",
        "history_title":   "Battery Usage History",
        "no_history":      "No data yet.\nRun the app longer to collect data.",
        "battery_pct":     "Battery: {percent}%",
        "low_line":        "Low threshold",
        "high_line":       "High threshold",
        "tray_settings":   "Settings",
        "tray_exit":       "Exit",
    },
}

# ================= Config =================
DEFAULT_CONFIG = {
    "low": 20, "high": 80, "interval": 60,
    "saver": False, "sound": True, "language": "ar", "theme": "dark",
}
INTERVALS = [10, 30, 60, 120, 300]

def load_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                return {**DEFAULT_CONFIG, **json.load(f)}
        except Exception:
            pass
    return DEFAULT_CONFIG.copy()

def _atomic_write_json(path, data, fsync=False):
    """Write via a temp file + os.replace so a crash mid-write cannot
    truncate the real file. fsync costs real disk time, so it is reserved
    for data we cannot afford to lose."""
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            if fsync:
                f.flush()
                os.fsync(f.fileno())
        os.replace(tmp, path)
    except Exception as e:
        logging.error(f"Write failed for {os.path.basename(path)}: {e}")
        try:
            os.remove(tmp)
        except OSError:
            pass


def save_config(cfg):
    # Settings are cheap to write and expensive to lose - worth the fsync.
    _atomic_write_json(CONFIG_FILE, cfg, fsync=True)

# ================= History =================
MAX_HISTORY = 500

def load_history():
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return []

def save_history(history):
    # Losing the last sample is harmless, so no fsync here.
    _atomic_write_json(HISTORY_FILE, history[-MAX_HISTORY:], fsync=False)

# ================= Logging =================
# Rotating, not unbounded: the app runs for months in the tray.
# 1 MB x 3 backups caps the log at 4 MB no matter how long it runs.
_log_handler = RotatingFileHandler(
    os.path.join(DATA_DIR, "battery_alert.log"),
    maxBytes=1024 * 1024,
    backupCount=3,
    encoding="utf-8",
)
_log_handler.setFormatter(logging.Formatter("%(asctime)s - %(message)s"))
_root_logger = logging.getLogger()
_root_logger.setLevel(logging.INFO)
_root_logger.addHandler(_log_handler)

# ================= Windows Startup =================
APP_NAME = "BatteryAlert"
RUN_KEY  = r"Software\Microsoft\Windows\CurrentVersion\Run"

def _startup_value():
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    return f'"{sys.executable}" "{os.path.abspath(__file__)}"'

def is_in_startup():
    key = None
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ)
        winreg.QueryValueEx(key, APP_NAME)
        return True
    except Exception:
        return False
    finally:
        if key:
            winreg.CloseKey(key)

def add_to_startup():
    key = None
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE)
        winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, _startup_value())
        logging.info("Added to Windows Startup")
        return True
    except Exception as e:
        logging.error(f"Startup registration failed: {e}")
        return False
    finally:
        if key:
            winreg.CloseKey(key)

def remove_from_startup():
    key = None
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE)
        winreg.DeleteValue(key, APP_NAME)
        logging.info("Removed from Windows Startup")
        return True
    except Exception as e:
        logging.error(f"Startup removal failed: {e}")
        return False
    finally:
        if key:
            winreg.CloseKey(key)

# ================= Single Instance =================
# Two copies of this app would mean two tray icons and two writers racing on
# battery_history.json. A named kernel mutex is the native Windows answer:
# no leftover files, no firewall prompts, and the kernel releases it even if
# the process is killed. "Local\\" scopes it per user session, matching the
# rest of the app (per-user HKCU startup key, per-user config).
MUTEX_NAME = r"Local\BatteryAlert_SingleInstance"
SHOW_EVENT_NAME = r"Local\BatteryAlert_ShowWindow"

ERROR_ALREADY_EXISTS = 183
EVENT_MODIFY_STATE = 0x0002
WAIT_OBJECT_0 = 0x00000000
INFINITE = 0xFFFFFFFF

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
_k32.CreateMutexW.restype = wintypes.HANDLE
_k32.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
_k32.CreateEventW.restype = wintypes.HANDLE
_k32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
_k32.OpenEventW.restype = wintypes.HANDLE
_k32.SetEvent.argtypes = [wintypes.HANDLE]
_k32.SetEvent.restype = wintypes.BOOL
_k32.WaitForMultipleObjects.argtypes = [
    wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE), wintypes.BOOL, wintypes.DWORD
]
_k32.WaitForMultipleObjects.restype = wintypes.DWORD
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
_k32.CloseHandle.restype = wintypes.BOOL


class SingleInstance:
    """Owns the instance mutex and the show-window signalling channel.

    The first process to construct this becomes the primary and listens for
    a named event. Any later process finds the mutex taken, pulses that event
    so the primary surfaces its settings window, and exits.
    """

    def __init__(self):
        self._mutex = _k32.CreateMutexW(None, False, MUTEX_NAME)
        self.is_primary = bool(self._mutex) and (
            ctypes.get_last_error() != ERROR_ALREADY_EXISTS
        )

        self._show_event = None
        self._quit_event = None
        self._thread = None

        if self.is_primary:
            # Auto-reset: each pulse wakes the listener exactly once.
            self._show_event = _k32.CreateEventW(None, False, False, SHOW_EVENT_NAME)
            # Manual-reset, unnamed: our own private shutdown signal.
            self._quit_event = _k32.CreateEventW(None, True, False, None)

    def signal_show(self):
        """Called by the *secondary* process: ask the primary to show itself."""
        handle = _k32.OpenEventW(EVENT_MODIFY_STATE, False, SHOW_EVENT_NAME)
        if not handle:
            return False
        try:
            return bool(_k32.SetEvent(handle))
        finally:
            _k32.CloseHandle(handle)

    def listen(self, on_show):
        """Start the primary's listener thread."""
        if not (self.is_primary and self._show_event and self._quit_event):
            return

        def _loop():
            handles = (wintypes.HANDLE * 2)(self._show_event, self._quit_event)
            while True:
                # bWaitAll=False -> wake on whichever fires first.
                result = _k32.WaitForMultipleObjects(2, handles, False, INFINITE)
                if result != WAIT_OBJECT_0:
                    break  # quit event, or the wait failed
                logging.info("Second instance launched - showing window")
                try:
                    on_show()
                except Exception as e:
                    logging.error(f"Show-on-second-instance failed: {e}")

        self._thread = threading.Thread(target=_loop, daemon=True)
        self._thread.start()

    def close(self):
        """Release the listener and every kernel handle we hold."""
        if self._quit_event:
            _k32.SetEvent(self._quit_event)
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None
        for attr in ("_show_event", "_quit_event", "_mutex"):
            handle = getattr(self, attr, None)
            if handle:
                _k32.CloseHandle(handle)
                setattr(self, attr, None)


# ================= Helpers =================
def play_sound(kind):
    try:
        beep = winsound.MB_ICONEXCLAMATION if kind == "warn" else winsound.MB_OK
        winsound.MessageBeep(beep)
    except Exception:
        pass

def format_time_left(secsleft, plugged, lang):
    ls = STRINGS.get(lang, STRINGS["en"])
    if plugged:
        return ls["time_charging"]
    if secsleft is None or secsleft < 0:
        return ls["time_unknown"]
    h = secsleft // 3600
    m = (secsleft % 3600) // 60
    time_str = f"{h}h {m}m" if h > 0 else f"{m}m"
    return ls["time_left"].format(time=time_str)

# ================= Alert popup window =================
class AlertPopup:
    """Small frameless always-on-top window in the screen corner.

    Chosen over a Windows toast because a toast is silently swallowed by
    Focus Assist / full-screen apps - exactly when the alert matters most.
    """

    WIDTH   = 340
    HEIGHT  = 112
    MARGIN  = 16

    def __init__(self):
        self._window = None
        self._payload = {}
        self._lock = threading.Lock()
        # Bumped whenever the current alert is replaced or taken down; lets a
        # slow create_window notice it was superseded before publishing.
        self._generation = 0

    # --- js_api ---
    def get_payload(self):
        return self._payload

    def close_alert(self):
        self._destroy()

    # --- python side ---
    def show(self, title, msg, kind, theme, lang):
        # The alert has no timeout: it stays up until the charger state answers
        # it (BatteryMonitor calls dismiss) or the user closes it. An alert that
        # vanishes after ten seconds is useless if you were away from the desk.
        self._destroy()

        # webview.create_window marshals onto the WinForms UI thread and blocks
        # until it returns. Holding self._lock across that would be a lock held
        # over a blocking call, so the window is created outside the lock and
        # only the bookkeeping happens inside it.
        with self._lock:
            self._payload = {
                "title": title,
                "msg":   msg,
                "kind":  kind,
                "theme": theme,
                "dir":   "rtl" if lang == "ar" else "ltr",
            }
            generation = self._generation = self._generation + 1

        try:
            screen = webview.screens[0]
            x = screen.width  - self.WIDTH  - self.MARGIN
            y = screen.height - self.HEIGHT - self.MARGIN - 48  # clear the taskbar
        except Exception:
            x, y = 100, 100

        try:
            window = webview.create_window(
                "Battery Alert",
                url=ALERT_HTML,
                js_api=self,
                width=self.WIDTH,
                height=self.HEIGHT,
                x=x,
                y=y,
                frameless=True,
                easy_drag=False,
                resizable=False,
                on_top=True,
                text_select=False,
            )
        except Exception as e:
            logging.error(f"Alert window failed: {e}")
            return

        with self._lock:
            if generation != self._generation:
                # A newer alert overtook us while we were blocked - this window
                # is already obsolete, so drop it instead of publishing it.
                try:
                    window.destroy()
                except Exception:
                    pass
                return

            self._window = window

    def dismiss(self, kind):
        """Take the alert down only if the alert on screen is of this kind.

        A low-battery alert is answered by plugging in, a full-battery one by
        unplugging; each must ignore the other's resolution.
        """
        self._destroy(kind=kind)

    def _destroy(self, kind=None):
        # window.destroy() marshals to the UI thread and blocks, so the window
        # is detached under the lock and destroyed outside it.
        with self._lock:
            if self._window is None:
                return
            if kind is not None and self._payload.get("kind") != kind:
                return
            self._generation += 1
            window = self._window
            self._window = None

        try:
            window.destroy()
        except Exception:
            pass

# ================= Battery Monitor =================
class BatteryMonitor:
    # Poll interval used only while an alert is on screen awaiting the charger.
    ALERT_INTERVAL = 5

    def __init__(self, cfg, alert_popup):
        self.cfg   = cfg
        self.alert = alert_popup

        self.low      = cfg["low"]
        self.high     = cfg["high"]
        self.interval = cfg["interval"]
        self.lang     = cfg["language"]
        self.theme    = cfg["theme"]
        self.sound    = cfg["sound"]
        self.saver    = cfg["saver"]

        self.monitoring      = False
        self.low_triggered   = False
        self.high_triggered  = False
        self.saver_triggered = False

        self.icon_callback    = None  # (percent) -> None
        self.battery_callback = None  # (percent, plugged, secsleft) -> None

        self.history       = load_history()
        self._last_percent = None
        self._last_plugged = None
        self._wake         = threading.Event()

        # Cache tray images once at startup to avoid disk reads on every update
        self._img_cache: dict = {}
        for name in ("battery_red.png", "battery.png", "battery_green.png"):
            try:
                self._img_cache[name] = Image.open(os.path.join(RESOURCE_DIR, name))
            except Exception:
                self._img_cache[name] = Image.new("RGB", (64, 64), "gray")

    def _t(self, key, **kw):
        s = STRINGS.get(self.lang, STRINGS["en"]).get(key, key)
        return s.format(**kw) if kw else s

    def notify(self, title_key, msg_key, percent, kind):
        logging.info(f"Alert: {kind} at {percent}%")
        if self.sound:
            threading.Thread(target=play_sound, args=(kind,), daemon=True).start()
        self.alert.show(
            self._t(title_key),
            self._t(msg_key, percent=percent),
            kind,
            self.theme,
            self.lang,
        )

    def tray_image(self, percent):
        if percent < self.low:
            name = "battery_red.png"
        elif percent > self.high:
            name = "battery_green.png"
        else:
            name = "battery.png"
        return self._img_cache[name]

    def enable_battery_saver(self):
        try:
            subprocess.run(
                ["powercfg", "/setdcvalueindex", "SCHEME_CURRENT",
                 "SUB_ENERGYSAVER", "ESBATTTHRESHOLD", "100"],
                check=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            subprocess.run(
                ["powercfg", "/setactive", "SCHEME_CURRENT"],
                check=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            logging.info("Battery Saver ENABLED")
        except Exception as e:
            logging.error(f"Battery Saver failed: {e}")

    def start(self):
        if not self.monitoring:
            self.monitoring = True
            threading.Thread(target=self._monitor, daemon=True).start()

    def stop(self):
        self.monitoring = False
        self._wake.set()

    def poke(self):
        """Force an immediate re-read (used after settings change / window shown)."""
        self._wake.set()

    def read_now(self):
        battery = psutil.sensors_battery()
        if not battery:
            return None
        return int(battery.percent), battery.power_plugged, battery.secsleft

    def _monitor(self):
        while self.monitoring:
            reading = self.read_now()
            if reading is None:
                self._wake.wait(self.interval)
                self._wake.clear()
                continue

            percent, plugged, secsleft = reading

            # One line per *change*, not per poll: at a 60s interval a
            # per-poll log is ~1440 near-identical lines a day, which buries
            # the events that actually matter.
            if percent != self._last_percent or plugged != self._last_plugged:
                logging.info(f"{percent}% | {'plugged' if plugged else 'unplugged'}")
                self._last_plugged = plugged

            # Record history only when % changes, keep list bounded in memory
            if percent != self._last_percent:
                self._last_percent = percent
                ts = datetime.now().strftime("%m/%d %H:%M")
                self.history.append({"t": ts, "p": percent, "c": plugged})
                if len(self.history) > MAX_HISTORY:
                    self.history = self.history[-MAX_HISTORY:]
                save_history(self.history)

            if self.icon_callback:
                self.icon_callback(percent)
            if self.battery_callback:
                self.battery_callback(percent, plugged, secsleft)

            # Battery saver
            if not plugged and self.saver and not self.saver_triggered:
                self.enable_battery_saver()
                self.saver_triggered = True
            if plugged:
                self.saver_triggered = False

            # An alert that is still on screen is answered by the charger:
            # plugging in answers "low", unplugging answers "full". Clearing
            # the flag too means unplugging again at a low charge re-alerts.
            if self.low_triggered and plugged:
                self.alert.dismiss("warn")
                self.low_triggered = False
            if self.high_triggered and not plugged:
                self.alert.dismiss("info")
                self.high_triggered = False

            # Low alert
            if percent <= self.low and not plugged and not self.low_triggered:
                self.notify("low_title", "low_msg", percent, "warn")
                self.low_triggered = True
            if percent > self.low + 5:
                self.low_triggered = False

            # High alert
            if percent >= self.high and plugged and not self.high_triggered:
                self.notify("high_title", "high_msg", percent, "info")
                self.high_triggered = True
            if percent < self.high - 5:
                self.high_triggered = False

            # While an alert is waiting for the user to touch the charger, poll
            # fast so it clears promptly once they do instead of lingering for
            # up to a full interval. Logging is change-only, so this adds no noise.
            pending = self.low_triggered or self.high_triggered
            self._wake.wait(self.ALERT_INTERVAL if pending else self.interval)
            self._wake.clear()

# ================= Tray =================
class TrayIcon:
    def __init__(self, monitor, app):
        self.monitor = monitor
        self.app     = app
        self.icon    = None

    def update(self, percent):
        if self.icon:
            self.icon.icon  = self.monitor.tray_image(percent)
            self.icon.title = self.monitor._t("battery_pct", percent=percent)

    def run(self):
        self.icon = pystray.Icon(
            "Battery Alert",
            self.monitor.tray_image(50),
            title="Battery Alert",
            # Callable labels, not fixed strings: pystray re-evaluates them on
            # update_menu(), so switching language relabels the menu in place
            # instead of forcing us to tear the icon down and rebuild it.
            menu=pystray.Menu(
                TrayItem(lambda item: self.monitor._t("tray_settings"),
                         self._open, default=True),
                TrayItem(lambda item: self.monitor._t("tray_exit"), self._exit),
            ),
        )
        self.monitor.icon_callback = self.update
        self.icon.run()

    def refresh(self):
        """Re-render the menu after a language change."""
        if self.icon:
            try:
                self.icon.update_menu()
            except Exception as e:
                logging.error(f"Tray menu refresh failed: {e}")

    def _open(self, icon, item):
        self.app.show_window()

    def _exit(self, icon, item):
        self.monitor.stop()
        icon.stop()
        self.app.shutdown()

# ================= js_api bridge =================
class Api:
    """Thin surface exposed to JavaScript.

    Kept separate from BatteryApp on purpose: pywebview walks the js_api
    object's attributes, and a live Window reference on it sends that walk
    into the WinForms object graph. Only `_app` lives here, and pywebview
    skips underscore-prefixed names.
    """

    def __init__(self, app):
        self._app = app

    def get_init(self):            return self._app.get_init()
    def frontend_ready(self):      return self._app.frontend_ready()
    def set_lang(self, lang):      return self._app.set_lang(lang)
    def set_theme(self, theme):    return self._app.set_theme(theme)
    def get_history(self):         return self._app.get_history()
    def minimize(self):            return self._app.minimize()
    def hide_window(self):         return self._app.hide_window()

    def set_toggle(self, name, value):
        return self._app.set_toggle(name, value)

    def save_settings(self, low, high, interval):
        return self._app.save_settings(low, high, interval)

    def resize_for_history(self, opening):
        return self._app.resize_for_history(opening)

# ================= App =================
class BatteryApp:
    WIDTH        = 340
    HEIGHT       = 640
    HIST_WIDTH   = 640
    HIST_HEIGHT  = 470

    def __init__(self, instance=None):
        self.instance = instance
        self.cfg   = load_config()
        self.lang  = self.cfg["language"]
        self.theme = self.cfg["theme"]

        self.window      = None
        self.visible     = False
        self.ui_ready    = False
        # pywebview catches and logs the ObjectDisposedException from a dead
        # WebView2 itself, so our try/except never sees it - the only defence
        # is to stop pushing once the window is gone.
        self.window_dead = False
        self._last       = None   # last (percent, plugged, secsleft)

        self.alert   = AlertPopup()
        self.monitor = BatteryMonitor(self.cfg, self.alert)
        self.monitor.battery_callback = self._on_battery

        self.tray = TrayIcon(self.monitor, self)

    # ---------------- text ----------------
    def _t(self, key, **kw):
        s = STRINGS.get(self.lang, STRINGS["en"]).get(key, key)
        return s.format(**kw) if kw else s

    # ---------------- js_api ----------------
    def get_init(self):
        return {
            "strings":   STRINGS.get(self.lang, STRINGS["en"]),
            "language":  self.lang,
            "theme":     self.theme,
            "low":       self.cfg["low"],
            "high":      self.cfg["high"],
            "interval":  self.cfg["interval"],
            "intervals": INTERVALS,
            "saver":     self.cfg["saver"],
            "sound":     self.cfg["sound"],
            "startup":   is_in_startup(),
        }

    def frontend_ready(self):
        self.ui_ready = True
        logging.info("UI ready")
        self._push_battery()
        return True

    def set_lang(self, lang):
        if lang not in STRINGS:
            lang = "en"
        self.lang = lang
        self.monitor.lang = lang
        self.cfg["language"] = lang
        save_config(self.cfg)
        self.tray.refresh()
        self._push_battery()
        return STRINGS[lang]

    def set_theme(self, theme):
        self.theme = "light" if theme == "light" else "dark"
        self.monitor.theme = self.theme
        self.cfg["theme"] = self.theme
        save_config(self.cfg)
        return True

    def set_toggle(self, name, value):
        value = bool(value)
        if name == "startup":
            ok = add_to_startup() if value else remove_from_startup()
            return ok
        if name in ("saver", "sound"):
            self.cfg[name] = value
            setattr(self.monitor, name, value)
            if name == "saver" and not value:
                self.monitor.saver_triggered = False
            save_config(self.cfg)
        return True

    def save_settings(self, low, high, interval):
        try:
            low  = int(low)
            high = int(high)
            interval = int(interval)
        except (TypeError, ValueError):
            return {"ok": False, "msg": self._t("validation_msg")}

        if not (0 <= low < high <= 100):
            return {"ok": False, "msg": self._t("validation_msg")}
        if interval not in INTERVALS:
            interval = 60

        self.monitor.low      = low
        self.monitor.high     = high
        self.monitor.interval = interval

        self.cfg.update({"low": low, "high": high, "interval": interval})
        save_config(self.cfg)
        logging.info(f"Settings saved: low={low}%, high={high}%, interval={interval}s")

        self.monitor.poke()
        return {"ok": True, "msg": self._t("settings_saved"),
                "low": low, "high": high, "interval": interval}

    def get_history(self):
        return self.monitor.history

    def resize_for_history(self, opening):
        if not self.window:
            return True
        try:
            if opening:
                self.window.resize(self.HIST_WIDTH, self.HIST_HEIGHT)
            else:
                self.window.resize(self.WIDTH, self.HEIGHT)
        except Exception as e:
            logging.error(f"Resize failed: {e}")
        return True

    def minimize(self):
        if self.window:
            try:
                self.window.minimize()
            except Exception:
                pass
        return True

    def hide_window(self):
        """The X button hides to tray; only the tray menu really exits."""
        if self.window:
            try:
                self.window.hide()
            except Exception:
                pass
        self.visible = False
        return True

    # ---------------- window control ----------------
    def show_window(self):
        if not self.window:
            return
        try:
            self.window.show()
            self.window.restore()
        except Exception:
            pass
        self.visible = True
        self.monitor.poke()
        self._push_battery()

    def _on_window_closed(self):
        self.window_dead = True

    def shutdown(self):
        self.window_dead = True
        self.alert._destroy()
        if self.window:
            try:
                self.window.destroy()
            except Exception:
                pass

    # ---------------- battery -> UI ----------------
    def _on_battery(self, percent, plugged, secsleft):
        self._last = (percent, plugged, secsleft)
        self._push_battery()

    def _push_battery(self):
        # Skip entirely while hidden in the tray - no webview work at all.
        if not (self.window and self.visible and self.ui_ready and self._last):
            return
        if self.window_dead or self.window.events.closed.is_set():
            return
        percent, plugged, secsleft = self._last
        time_text = format_time_left(secsleft, plugged, self.lang)
        js = (
            "window.appBridge && window.appBridge.updateBattery("
            f"{percent}, {json.dumps(bool(plugged))}, {json.dumps(time_text)})"
        )
        try:
            self.window.evaluate_js(js)
        except Exception as e:
            logging.error(f"UI push failed: {e}")

    # ---------------- run ----------------
    def run(self):
        logging.info(f"Battery Alert v{APP_VERSION} starting")
        first_run = not os.path.exists(CONFIG_FILE)
        if first_run:
            save_config(self.cfg)
            add_to_startup()

        # "--show" forces the window open on launch (handy for testing)
        self.visible = first_run or "--show" in sys.argv

        self.window = webview.create_window(
            self._t("title"),
            url=INDEX_HTML,
            js_api=Api(self),
            width=self.WIDTH,
            height=self.HEIGHT,
            frameless=True,
            easy_drag=False,          # dragging is limited to .pywebview-drag-region
            resizable=False,
            zoomable=False,
            text_select=False,
            hidden=not self.visible,  # normally starts silently in the tray
            background_color="#181818",
        )
        self.window.events.closed += self._on_window_closed

        self.monitor.start()
        threading.Thread(target=self.tray.run, daemon=True).start()

        # A second launch pulses a named event; surface the window in response.
        if self.instance:
            self.instance.listen(self.show_window)

        webview.start(debug=False)

        # webview.start returns once the main window is destroyed
        self.monitor.stop()
        if self.tray.icon:
            try:
                self.tray.icon.stop()
            except Exception:
                pass

# ================= Run =================
if __name__ == "__main__":
    instance = SingleInstance()
    if not instance.is_primary:
        # Already running: nudge the live copy to show its settings, then go.
        instance.signal_show()
        instance.close()
        sys.exit(0)

    try:
        BatteryApp(instance).run()
    finally:
        instance.close()
