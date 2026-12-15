"""Windows browser tab and window scanner/activator via Win32 and UI Automation."""
import ctypes as C
from ctypes import wintypes as W
import os
import threading
import uuid


BROWSERS = frozenset({
    "arc.exe", "brave.exe", "browser.exe", "chrome.exe", "comet.exe",
    "firefox.exe", "floorp.exe", "iexplore.exe", "librewolf.exe",
    "msedge.exe", "opera.exe", "thorium.exe", "vivaldi.exe", "waterfox.exe",
    "zen.exe",
})

IGNORED_EXES = frozenset({
    "applicationframehost.exe", "lockapp.exe", "searchhost.exe",
    "shellexperiencehost.exe", "startmenuexperiencehost.exe", "textinputhost.exe",
})

_DASHES = str.maketrans({"\u2013": "-", "\u2014": "-"})
_RPC_E_CHANGED_MODE = -2147417850
_SW_RESTORE = 9
_ASFW_ANY = 0xFFFFFFFF

_CLSID_CUIAutomation = "ff48dba4-60ef-4201-aa87-54103eef594e"
_IID_IUIAutomation = "30cbe57d-d9d0-452a-ab13-7ac5ac4825ee"
_IID_SelectionItem = "a8efa66a-0fda-421a-9194-38021f3578ea"
_IID_Invoke = "fb377fbe-8ea6-46d5-9c73-6499642d3059"
_IID_Legacy = "828055ad-355b-4435-86d5-3b51c14a9b1b"

_UIA_ControlTypePropertyId = 30003
_UIA_TabItemControlTypeId = 50019
_TreeScope_Descendants = 4


class _GUID(C.Structure):
    _fields_ = [("Data1", W.DWORD), ("Data2", W.WORD),
                ("Data3", W.WORD), ("Data4", C.c_ubyte * 8)]

    @classmethod
    def from_str(cls, text):
        return cls.from_buffer_copy(uuid.UUID(text).bytes_le)


class _VariantData(C.Union):
    _fields_ = [("lVal", C.c_long), ("_ptr", C.c_void_p * 2)]


class _Variant(C.Structure):
    _fields_ = [("vt", W.WORD), ("wReserved1", W.WORD),
                ("wReserved2", W.WORD), ("wReserved3", W.WORD),
                ("data", _VariantData)]


_user32 = C.WinDLL("user32", use_last_error=True)
_kernel32 = C.WinDLL("kernel32", use_last_error=True)
_ole32 = C.WinDLL("ole32")
_oleaut32 = C.WinDLL("oleaut32")

_ENUM_CB = C.WINFUNCTYPE(W.BOOL, W.HANDLE, C.c_ssize_t)


def _api(lib, name, restype, *argtypes):
    fn = getattr(lib, name)
    fn.argtypes, fn.restype = argtypes, restype
    return fn


_enum_windows = _api(_user32, "EnumWindows", W.BOOL, _ENUM_CB, C.c_ssize_t)
_is_visible = _api(_user32, "IsWindowVisible", W.BOOL, W.HANDLE)
_is_iconic = _api(_user32, "IsIconic", W.BOOL, W.HANDLE)
_show_window = _api(_user32, "ShowWindow", W.BOOL, W.HANDLE, C.c_int)
_win_text_len = _api(_user32, "GetWindowTextLengthW", C.c_int, W.HANDLE)
_win_text = _api(_user32, "GetWindowTextW", C.c_int, W.HANDLE, W.LPWSTR, C.c_int)
_win_thread_pid = _api(_user32, "GetWindowThreadProcessId", W.DWORD, W.HANDLE, C.POINTER(W.DWORD))
_find_child = _api(_user32, "FindWindowExW", W.HANDLE, W.HANDLE, W.HANDLE, W.LPCWSTR, W.LPCWSTR)
_get_fg = _api(_user32, "GetForegroundWindow", W.HANDLE)
_set_fg = _api(_user32, "SetForegroundWindow", W.BOOL, W.HANDLE)
_bring_top = _api(_user32, "BringWindowToTop", W.BOOL, W.HANDLE)
_switch_win = _api(_user32, "SwitchToThisWindow", None, W.HANDLE, W.BOOL)
_allow_fg = _api(_user32, "AllowSetForegroundWindow", W.BOOL, W.DWORD)
_attach_input = _api(_user32, "AttachThreadInput", W.BOOL, W.DWORD, W.DWORD, W.BOOL)
_cur_tid = _api(_kernel32, "GetCurrentThreadId", W.DWORD)
_open_proc = _api(_kernel32, "OpenProcess", W.HANDLE, W.DWORD, W.BOOL, W.DWORD)
_img_name = _api(_kernel32, "QueryFullProcessImageNameW", W.BOOL, W.HANDLE, W.DWORD, W.LPWSTR, C.POINTER(W.DWORD))
_close = _api(_kernel32, "CloseHandle", W.BOOL, W.HANDLE)

_co_init = _api(_ole32, "CoInitializeEx", C.c_long, C.c_void_p, W.DWORD)
_co_uninit = _api(_ole32, "CoUninitialize", None)
_co_create = _api(_ole32, "CoCreateInstance", C.c_long,
                  C.POINTER(_GUID), C.c_void_p, W.DWORD,
                  C.POINTER(_GUID), C.POINTER(C.c_void_p))
_sys_free = _api(_oleaut32, "SysFreeString", None, C.c_void_p)

_IID_UIA_OBJ = _GUID.from_str(_IID_IUIAutomation)
_CLSID_UIA_OBJ = _GUID.from_str(_CLSID_CUIAutomation)
_PATTERNS = (
    (10010, _GUID.from_str(_IID_SelectionItem), 3),   # SelectionItemPattern.Select()
    (10000, _GUID.from_str(_IID_Invoke), 3),          # InvokePattern.Invoke()
    (10018, _GUID.from_str(_IID_Legacy), 4),          # LegacyIAccessible.DoDefaultAction()
)

_LOCK = threading.Lock()
_LAST_HWND = None


def normalize(text):
    """Case-fold and normalize typographic dashes for reliable tab matching."""
    return " ".join((text or "").translate(_DASHES).casefold().split())


def parse_terms(query):
    """Split '|' priority alternatives cleanly while ignoring blanks."""
    terms = [normalize(part) for part in (query or "").split("|")]
    return [term for term in terms if term]


def match_term_index(terms, title="", exe=""):
    """Return lowest matching term index (0 = highest priority), or None."""
    norm_title = normalize(title)
    norm_exe = (exe or "").casefold()
    base_exe = norm_exe[:-4] if norm_exe.endswith(".exe") else norm_exe
    for idx, term in enumerate(terms):
        if term in norm_title or (norm_exe and term in (norm_exe, base_exe)):
            return idx
    return None


def _vcall(ptr, slot, restype, *argtypes):
    vt = C.cast(ptr, C.POINTER(C.POINTER(C.c_void_p))).contents
    return C.WINFUNCTYPE(restype, C.c_void_p, *argtypes)(vt[slot])


def _release(ptr):
    if ptr:
        try:
            _vcall(ptr, 2, C.c_ulong)(ptr)
        except Exception:
            pass


def _window_title(hwnd):
    length = _win_text_len(hwnd)
    if length <= 0:
        return ""
    buf = C.create_unicode_buffer(length + 1)
    _win_text(hwnd, buf, len(buf))
    return buf.value


def _process_exe(process_id):
    handle = _open_proc(0x1000, False, process_id)
    if not handle:
        return ""
    try:
        buf = C.create_unicode_buffer(1024)
        n = W.DWORD(len(buf))
        if _img_name(handle, 0, buf, C.byref(n)):
            return os.path.basename(buf.value).lower()
        return ""
    finally:
        _close(handle)


def _window_exe(hwnd, process_id):
    exe = _process_exe(process_id)
    if exe == "applicationframehost.exe" and hwnd:
        core = _find_child(hwnd, None, "Windows.UI.Core.CoreWindow", None)
        if core:
            child_pid = W.DWORD()
            _win_thread_pid(core, C.byref(child_pid))
            if child_pid.value and child_pid.value != process_id:
                child_exe = _process_exe(child_pid.value)
                if child_exe:
                    return child_exe
    return exe


def _visible_windows():
    """Return visible top-level windows in Z-order: [(hwnd, exe, title), ...]."""
    own = os.getpid()
    windows = []

    def visit(hwnd, _lp):
        if _is_visible(hwnd):
            pid_val = W.DWORD()
            _win_thread_pid(hwnd, C.byref(pid_val))
            if pid_val.value and pid_val.value != own:
                title = _window_title(hwnd)
                if title:
                    exe = _window_exe(hwnd, pid_val.value)
                    if exe not in IGNORED_EXES:
                        windows.append((hwnd, exe, title))
        return True

    cb = _ENUM_CB(visit)
    _enum_windows(cb, 0)
    return windows


def activate_window(hwnd):
    """Restore if minimized and reliably raise a top-level window to foreground."""
    if _is_iconic(hwnd):
        _show_window(hwnd, _SW_RESTORE)
    _allow_fg(_ASFW_ANY)
    _bring_top(hwnd)
    if _set_fg(hwnd) and _get_fg() == hwnd:
        return True
    fg = _get_fg()
    cur = _cur_tid()
    fg_tid = _win_thread_pid(fg, None) if fg else 0
    tgt_tid = _win_thread_pid(hwnd, None)
    attached = []
    try:
        for tid in {fg_tid, tgt_tid}:
            if tid and tid != cur and _attach_input(cur, tid, True):
                attached.append(tid)
        _bring_top(hwnd)
        _set_fg(hwnd)
    finally:
        for tid in attached:
            _attach_input(cur, tid, False)
    if _get_fg() != hwnd:
        _switch_win(hwnd, True)
    return _get_fg() == hwnd


def _activate_uia_tab(tab_el):
    """Switch to a browser TabItem via SelectionItem -> Invoke -> LegacyIAccessible."""
    for pat_id, iid_obj, slot in _PATTERNS:
        pat = C.c_void_p()
        hr = _vcall(tab_el, 14, C.c_long, C.c_int, C.POINTER(_GUID),
                    C.POINTER(C.c_void_p))(tab_el, pat_id, C.byref(iid_obj), C.byref(pat))
        if hr >= 0 and pat:
            try:
                if _vcall(pat, slot, C.c_long)(pat) >= 0:
                    return True
            finally:
                _release(pat)
    return False


def _order_browsers(windows, last_hwnd):
    browsers = [w for w in windows if w[1] in BROWSERS]
    if last_hwnd:
        browsers.sort(key=lambda w: 0 if w[0] == last_hwnd else 1)
    return browsers


def _scan_and_select_browser_tab(browser_windows, terms):
    """Search UIA TabItem elements across browser windows and select the best match."""
    hr = _co_init(None, 0)
    need_uninit = hr in (0, 1)
    if hr < 0 and hr != _RPC_E_CHANGED_MODE:
        return None
    uia = C.c_void_p()
    cond = C.c_void_p()
    best_rank = None
    best_hwnd = None
    best_title = None
    best_tab = None
    try:
        if _co_create(C.byref(_CLSID_UIA_OBJ), None, 1, C.byref(_IID_UIA_OBJ), C.byref(uia)) < 0 or not uia:
            return None
        val = _Variant(vt=3)
        val.data.lVal = _UIA_TabItemControlTypeId
        if _vcall(uia, 23, C.c_long, C.c_long, _Variant, C.POINTER(C.c_void_p))(
                uia, _UIA_ControlTypePropertyId, val, C.byref(cond)) < 0 or not cond:
            return None
        for hwnd, exe, _win_title in browser_windows:
            el = C.c_void_p()
            arr = C.c_void_p()
            try:
                if _vcall(uia, 6, C.c_long, W.HANDLE, C.POINTER(C.c_void_p))(uia, hwnd, C.byref(el)) < 0 or not el:
                    continue
                if _vcall(el, 6, C.c_long, C.c_int, C.c_void_p, C.POINTER(C.c_void_p))(
                        el, _TreeScope_Descendants, cond, C.byref(arr)) < 0 or not arr:
                    continue
                count = C.c_int()
                if _vcall(arr, 3, C.c_long, C.POINTER(C.c_int))(arr, C.byref(count)) < 0:
                    continue
                for i in range(count.value):
                    tab = C.c_void_p()
                    if _vcall(arr, 4, C.c_long, C.c_int, C.POINTER(C.c_void_p))(arr, i, C.byref(tab)) < 0 or not tab:
                        continue
                    bstr = C.c_void_p()
                    tab_name = ""
                    if _vcall(tab, 23, C.c_long, C.POINTER(C.c_void_p))(tab, C.byref(bstr)) >= 0 and bstr.value:
                        tab_name = C.wstring_at(bstr.value)
                    if bstr.value:
                        _sys_free(bstr)
                    rank = match_term_index(terms, tab_name, exe)
                    if rank is not None and (best_rank is None or rank < best_rank):
                        _release(best_tab)
                        best_rank, best_hwnd, best_title, best_tab = rank, hwnd, tab_name, tab
                        if rank == 0:
                            break
                    else:
                        _release(tab)
            finally:
                _release(arr)
                _release(el)
            if best_rank == 0:
                break
        if best_tab is not None:
            if _is_iconic(best_hwnd):
                _show_window(best_hwnd, _SW_RESTORE)
            activated = _activate_uia_tab(best_tab)
            activate_window(best_hwnd)
            if activated:
                return (best_hwnd, best_title)
    finally:
        _release(best_tab)
        _release(cond)
        _release(uia)
        if need_uninit:
            _co_uninit()
    return None


def focus_target(query):
    """Find and bring forward a matching browser tab or top-level window."""
    global _LAST_HWND
    terms = parse_terms(query)
    if not terms:
        raise ValueError("Enter a tab or window name to search for.")
    windows = _visible_windows()
    with _LOCK:
        last_hwnd = _LAST_HWND

    # Rank active top-level matches by term index, preferring browsers over non-browsers.
    best_win = None  # ((rank, is_other), hwnd, exe, title)
    for hwnd, exe, title in windows:
        rank = match_term_index(terms, title, exe)
        if rank is not None:
            score = (rank, 0 if exe in BROWSERS else 1)
            if best_win is None or score < best_win[0]:
                best_win = (score, hwnd, exe, title)
                if score == (0, 0):
                    break

    if best_win is not None and best_win[0] == (0, 0):
        _, hwnd, exe, title = best_win
        activate_window(hwnd)
        with _LOCK:
            _LAST_HWND = hwnd
        return title

    # Scan open browser tab strips so inactive tabs (e.g. Meet behind other tabs)
    # win over lower-priority terms or unrelated windows.
    browsers = _order_browsers(windows, last_hwnd)
    if browsers:
        hit = _scan_and_select_browser_tab(browsers, terms)
        if hit is not None:
            hwnd, tab_title = hit
            with _LOCK:
                _LAST_HWND = hwnd
            return tab_title

    if best_win is not None:
        _, hwnd, exe, title = best_win
        activate_window(hwnd)
        if exe in BROWSERS:
            with _LOCK:
                _LAST_HWND = hwnd
        return title

    raise RuntimeError(f"No open browser tab or window matched: {query}")
