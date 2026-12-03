"""Observe Windows session display power and the running screen saver."""
import ctypes
from ctypes import wintypes
import time
import uuid


SESSION_DISPLAY = uuid.UUID("2b84c20e-ad23-4ddf-93db-05ffbd7efca5").bytes_le
PBT_POWERSETTINGCHANGE = 0x8013
DEVICE_NOTIFY_CALLBACK = 2
SPI_GETSCREENSAVERRUNNING = 0x0072
WTS_CURRENT_SESSION = 0xffffffff
WTSSessionInfoEx = 25


class SessionInfoPrefix(ctypes.Structure):
    # WTSINFOEXW's level-1 union is 8-byte aligned (it contains LARGE_INTEGERs).
    # Only this fixed prefix of the Windows-owned buffer is read.
    _fields_ = [("level", wintypes.DWORD), ("padding", wintypes.DWORD),
                ("session_id", wintypes.DWORD), ("connection_state", ctypes.c_int),
                ("session_flags", wintypes.LONG)]


class DisplaySetting(ctypes.Structure):
    _fields_ = [("guid", ctypes.c_ubyte * 16), ("length", wintypes.DWORD),
                ("state", wintypes.DWORD)]


PowerCallback = ctypes.WINFUNCTYPE(wintypes.DWORD, ctypes.c_void_p, wintypes.ULONG,
                                    ctypes.POINTER(DisplaySetting))


class Subscription(ctypes.Structure):
    _fields_ = [("callback", PowerCallback), ("context", ctypes.c_void_p)]


class ScreenPower:
    def __init__(self):
        self.display_on = None
        self.saver_running = True
        self.session_unlocked = False
        self.next_check = 0
        self.handle = wintypes.HANDLE()
        self.subscription = Subscription(PowerCallback(self._display_changed), None)
        self.power = ctypes.WinDLL("powrprof")
        register = self.power.PowerSettingRegisterNotification
        register.argtypes = [ctypes.POINTER(ctypes.c_ubyte * 16), wintypes.DWORD,
                             ctypes.POINTER(Subscription), ctypes.POINTER(wintypes.HANDLE)]
        register.restype = wintypes.DWORD
        self.power.PowerSettingUnregisterNotification.argtypes = [wintypes.HANDLE]
        self.power.PowerSettingUnregisterNotification.restype = wintypes.DWORD
        self.query = ctypes.WinDLL("user32").SystemParametersInfoW
        self.query.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT]
        self.query.restype = wintypes.BOOL
        self.wts = ctypes.WinDLL("wtsapi32")
        self.wts.WTSQuerySessionInformationW.argtypes = [
            wintypes.HANDLE, wintypes.DWORD, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(wintypes.DWORD)]
        self.wts.WTSQuerySessionInformationW.restype = wintypes.BOOL
        self.wts.WTSFreeMemory.argtypes = [ctypes.c_void_p]
        self.wts.WTSFreeMemory.restype = None
        guid = (ctypes.c_ubyte * 16).from_buffer_copy(SESSION_DISPLAY)
        error = register(ctypes.byref(guid), DEVICE_NOTIFY_CALLBACK,
                         ctypes.byref(self.subscription), ctypes.byref(self.handle))
        if error:
            raise ctypes.WinError(error)

    def _display_changed(self, context, event, setting):
        if event == PBT_POWERSETTINGCHANGE and setting:
            update = setting.contents
            if bytes(update.guid) == SESSION_DISPLAY and update.length == 4:
                self.display_on = update.state in (1, 2)  # On or dimmed.
        return 0

    def _session_is_unlocked(self):
        address = ctypes.c_void_p()
        size = wintypes.DWORD()
        if not self.wts.WTSQuerySessionInformationW(None, WTS_CURRENT_SESSION, WTSSessionInfoEx,
                                                    ctypes.byref(address), ctypes.byref(size)):
            return False
        try:
            if not address.value or size.value < ctypes.sizeof(SessionInfoPrefix):
                return False
            info = SessionInfoPrefix.from_address(address.value)
            # WTSActive and WTS_SESSIONSTATE_UNLOCK, respectively.
            return info.level == 1 and info.connection_state == 0 and info.session_flags == 1
        finally:
            self.wts.WTSFreeMemory(address)

    def paused(self):
        if not self.display_on:
            self.next_check = 0
            return True
        now = time.monotonic()
        if now >= self.next_check:
            self.session_unlocked = self._session_is_unlocked()
            running = wintypes.BOOL()
            if self.query(SPI_GETSCREENSAVERRUNNING, 0, ctypes.byref(running), 0):
                self.saver_running = bool(running.value)
            self.next_check = now + 0.5
        return self.saver_running or not self.session_unlocked

    def close(self):
        self.power.PowerSettingUnregisterNotification(self.handle)
