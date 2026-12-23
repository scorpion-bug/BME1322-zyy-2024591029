# Apply app branding to the top-level windows of this launch only.
import ctypes as ct
from ctypes import wintypes as wt
import time

def watch(executable,path):
    import os
    k=ct.WinDLL('kernel32',use_last_error=True)
    k.OpenProcess.argtypes=[wt.DWORD,wt.BOOL,wt.DWORD]
    k.OpenProcess.restype=wt.HANDLE
    k.CloseHandle.argtypes=[wt.HANDLE]
    k.QueryFullProcessImageNameW.argtypes=[wt.HANDLE,wt.DWORD,wt.LPWSTR,ct.POINTER(wt.DWORD)]
    target=os.path.normcase(os.path.abspath(executable))
    def matches(pid):
        handle=k.OpenProcess(0x1000,False,pid)
        if not handle:return False
        try:
            buf=ct.create_unicode_buffer(32768)
            n=wt.DWORD(len(buf))
            return bool(k.QueryFullProcessImageNameW(handle,0,buf,ct.byref(n))) and os.path.normcase(buf.value)==target
        finally:k.CloseHandle(handle)
    u=ct.WinDLL('user32',use_last_error=True)
    callback=ct.WINFUNCTYPE(wt.BOOL,wt.HWND,wt.LPARAM)
    u.EnumWindows.argtypes=[callback,wt.LPARAM]
    u.GetWindowThreadProcessId.argtypes=[wt.HWND,ct.POINTER(wt.DWORD)]
    u.IsWindowVisible.argtypes=[wt.HWND]
    u.LoadImageW.argtypes=[wt.HINSTANCE,wt.LPCWSTR,wt.UINT,ct.c_int,ct.c_int,wt.UINT]
    u.LoadImageW.restype=wt.HANDLE
    u.SendMessageTimeoutW.argtypes=[wt.HWND,wt.UINT,wt.WPARAM,wt.LPARAM,wt.UINT,wt.UINT,ct.POINTER(ct.c_size_t)]
    icons=[u.LoadImageW(None,str(path),1,sz,sz,16) for sz in (32,64)]
    seen=set()
    u.GetClassNameW.argtypes=[wt.HWND,wt.LPWSTR,ct.c_int]
    found=set()
    def allowed(hwnd,pid):
        name=ct.create_unicode_buffer(128)
        u.GetClassNameW(hwnd,name,len(name))
        if not (name.value.startswith('Mozilla') or name.value=='#32770'):return False
        if pid not in found:
            if not matches(pid):return False
            found.add(pid)
        return True
    @callback
    def apply(hwnd,_):
        if not u.IsWindowVisible(hwnd):return True
        pid=wt.DWORD()
        u.GetWindowThreadProcessId(hwnd,ct.byref(pid))
        if not allowed(hwnd,pid.value):return True
        live.add(hwnd)
        if hwnd in seen and not refresh:return True
        for kind,icon in enumerate(icons):
            if not icon:continue
            result=ct.c_size_t()
            if not u.SendMessageTimeoutW(hwnd,128,kind,icon,2,100,ct.byref(result)):return True
        seen.add(hwnd)
        return True
    count=0
    last=time.monotonic()+40
    while time.monotonic()<last:
        live=set()
        refresh=count%25==0
        u.EnumWindows(apply,0)
        if live:last=time.monotonic()+5
        if refresh:found.clear()
        seen.intersection_update(live)
        count+=1
        time.sleep(.2)

if __name__=='__main__':
    from pathlib import Path
    root=Path(__file__).resolve().parent
    watch(root/'app/staging/PaperLibrary_win-x64/zotero.exe',root/'PaperReader.ico')
