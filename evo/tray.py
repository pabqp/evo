"""
Bandeja del Sistema nativa en Windows (System Tray) sin dependencias externas (ctypes + PIL).
Permite minimizar/ejecutar Evo en segundo plano con acceso rápido a la UI web, Centro Pro y cierre limpio.
"""

from __future__ import annotations

import ctypes
import sys
import threading
import webbrowser
from ctypes import wintypes
from pathlib import Path
from typing import Callable, Optional

from evo import config


def ensure_tray_icon_file() -> Path:
    """Genera un icono .ico monocromo estilo SiloClient en `data/evo_tray.ico` si no existe."""
    icon_path = config.DATA_DIR / "evo_tray.ico"
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    if icon_path.exists():
        return icon_path

    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (64, 64), (9, 9, 11, 255))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((2, 2, 61, 61), radius=14, outline=(255, 255, 255, 230), width=3)
    # Estética monograma "E" minimalista
    draw.rectangle((19, 16, 45, 22), fill=(255, 255, 255, 255))
    draw.rectangle((19, 16, 25, 48), fill=(255, 255, 255, 255))
    draw.rectangle((19, 29, 41, 35), fill=(255, 255, 255, 255))
    draw.rectangle((19, 42, 45, 48), fill=(255, 255, 255, 255))
    img.save(icon_path, format="ICO", sizes=[(16, 16), (32, 32), (64, 64)])
    return icon_path


_TRAY_THREAD: Optional[threading.Thread] = None
_TRAY_HWND: Optional[int] = None


def start_windows_tray(url: str, on_exit: Optional[Callable[[], None]] = None) -> bool:
    """Inicia el icono nativo en la bandeja del sistema de Windows en un hilo daemon dedicado."""
    global _TRAY_THREAD
    if sys.platform != "win32":
        return False
    if _TRAY_THREAD and _TRAY_THREAD.is_alive():
        return True

    icon_path = ensure_tray_icon_file()

    def _tray_pump():
        global _TRAY_HWND
        user32 = ctypes.windll.user32
        shell32 = ctypes.windll.shell32
        kernel32 = ctypes.windll.kernel32

        WM_DESTROY = 0x0002
        WM_COMMAND = 0x0111
        WM_USER = 0x0400
        WM_TRAYICON = WM_USER + 20
        WM_LBUTTONDBLCLK = 0x0203
        WM_RBUTTONUP = 0x0205

        NIM_ADD = 0x00000000
        NIM_DELETE = 0x00000002
        NIF_MESSAGE = 0x00000001
        NIF_ICON = 0x00000002
        NIF_TIP = 0x00000004
        IMAGE_ICON = 1
        LR_LOADFROMFILE = 0x0010
        MF_STRING = 0x0000
        MF_SEPARATOR = 0x0800
        TPM_LEFTALIGN = 0x0000
        TPM_BOTTOMALIGN = 0x0020

        ID_OPEN = 1001
        ID_OPEN_PRO = 1002
        ID_EXIT = 1099

        WNDPROC = ctypes.WINFUNCTYPE(wintypes.LPARAM, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

        class WNDCLASSW(ctypes.Structure):
            _fields_ = [
                ("style", wintypes.UINT),
                ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE),
                ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE),
                ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR),
            ]

        class NOTIFYICONDATAW(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("hWnd", wintypes.HWND),
                ("uID", wintypes.UINT),
                ("uFlags", wintypes.UINT),
                ("uCallbackMessage", wintypes.UINT),
                ("hIcon", wintypes.HICON),
                ("szTip", wintypes.WCHAR * 128),
            ]

        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.DefWindowProcW.restype = wintypes.LPARAM

        def _wnd_proc(hwnd, msg, wparam, lparam):
            if msg == WM_TRAYICON:
                ev = lparam & 0xFFFF
                if ev == WM_LBUTTONDBLCLK:
                    webbrowser.open(url)
                    return 0
                if ev == WM_RBUTTONUP:
                    menu = user32.CreatePopupMenu()
                    user32.AppendMenuW(menu, MF_STRING, ID_OPEN, "Abrir Evo AI")
                    user32.AppendMenuW(menu, MF_STRING, ID_OPEN_PRO, "Centro Pro · Audio y Seguridad")
                    user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
                    user32.AppendMenuW(menu, MF_STRING, ID_EXIT, "Salir de Evo")
                    pt = wintypes.POINT()
                    user32.GetCursorPos(ctypes.byref(pt))
                    user32.SetForegroundWindow(hwnd)
                    user32.TrackPopupMenu(menu, TPM_LEFTALIGN | TPM_BOTTOMALIGN, pt.x, pt.y, 0, hwnd, None)
                    user32.DestroyMenu(menu)
                    return 0
            elif msg == WM_COMMAND:
                cmd = wparam & 0xFFFF
                if cmd == ID_OPEN:
                    webbrowser.open(url)
                elif cmd == ID_OPEN_PRO:
                    webbrowser.open(f"{url.rstrip('/')}/?open=pro")
                elif cmd == ID_EXIT:
                    user32.PostMessageW(hwnd, WM_DESTROY, 0, 0)
                    if on_exit:
                        try:
                            on_exit()
                        except Exception:
                            pass
                return 0
            elif msg == WM_DESTROY:
                nid_del = NOTIFYICONDATAW()
                nid_del.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
                nid_del.hWnd = hwnd
                nid_del.uID = 1
                shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid_del))
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        wnd_proc_cb = WNDPROC(_wnd_proc)
        hinst = kernel32.GetModuleHandleW(None)
        cls_name = "EvoTrayHiddenWindowClass"

        wc = WNDCLASSW()
        wc.lpfnWndProc = wnd_proc_cb
        wc.hInstance = hinst
        wc.lpszClassName = cls_name
        user32.RegisterClassW(ctypes.byref(wc))

        hwnd = user32.CreateWindowExW(0, cls_name, "EvoTray", 0, 0, 0, 0, 0, None, None, hinst, None)
        _TRAY_HWND = hwnd
        if not hwnd:
            return

        hicon = user32.LoadImageW(None, str(icon_path), IMAGE_ICON, 32, 32, LR_LOADFROMFILE)
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_TRAYICON
        nid.hIcon = hicon
        nid.szTip = "Evo AI Desktop Assistant (En línea)"
        shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))

        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    _TRAY_THREAD = threading.Thread(target=_tray_pump, name="EvoWindowsTray", daemon=True)
    _TRAY_THREAD.start()
    return True
