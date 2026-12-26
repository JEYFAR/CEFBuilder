// Win32 windowing helpers (resize, fullscreen, focus) for cef_wrapper
// Licensed under MIT (c) 2026 Jeyfar

#include "wrapper_state.h"

static RECT GetMonitorRectForWindow(HWND hwnd) {
    HMONITOR hm = MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST);
    MONITORINFO mi;
    mi.cbSize = sizeof(mi);
    if (GetMonitorInfoW(hm, &mi)) return mi.rcWork;
    RECT r;
    SystemParametersInfoW(SPI_GETWORKAREA, 0, &r, 0);
    return r;
}

extern "C" CEF_API int cefwrapper_resize_browser(uint64 browser_or_parent_winid, int w, int h) {
    if (!g_cef_initialized.load()) return 0;
    uint64 target_hwnd = 0;
    uint64 parent_hwnd_id = 0;
    bool is_child = false;
    {
        std::lock_guard<std::mutex> lk(g_map_mutex);
        auto it = g_map.find(browser_or_parent_winid);
        if (it != g_map.end()) {
            it->second.last_w = w;
            it->second.last_h = h;
            // Si OnAfterCreated todavía no asignó el HWND del browser, no mover el parent
            if (!it->second.browser_hwnd) {
                return 1;
            }
            target_hwnd = it->second.browser_hwnd;
            parent_hwnd_id = it->second.parent_winid;
            if (g_fullscreen_callback.load()) {
                is_child = true;
            } else {
                is_child = !it->second.fullscreen;
            }
        }
    }
    if (!target_hwnd) target_hwnd = browser_or_parent_winid;
    if (!target_hwnd) return 0;

    RunOnUI([target_hwnd, parent_hwnd_id, w, h, is_child]() {
        CEF_REQUIRE_UI_THREAD();
        HWND hwnd = reinterpret_cast<HWND>(static_cast<UINT_PTR>(target_hwnd));
        if (!IsWindow(hwnd)) return;

        if (is_child) {
            int final_w = w;
            int final_h = h;
            if (parent_hwnd_id) {
                HWND parent = reinterpret_cast<HWND>(static_cast<UINT_PTR>(parent_hwnd_id));
                if (IsWindow(parent)) {
                    RECT rc;
                    if (GetClientRect(parent, &rc)) {
                        final_w = rc.right;
                        final_h = rc.bottom;
                    }
                }
            }
            SetWindowPos(hwnd, NULL, 0, 0, final_w, final_h, SWP_NOZORDER | SWP_NOACTIVATE);
        } else {
            SetWindowPos(hwnd, HWND_TOP, 0, 0, w, h, SWP_NOMOVE | SWP_NOZORDER | SWP_SHOWWINDOW);
        }
    });
    return 1;
}

extern "C" CEF_API void cefwrapper_set_focus(uint64 browser_hwnd_or_parent, int focus) {
    CefRefPtr<CefBrowser> browser = FindBrowser(browser_hwnd_or_parent);
    if (!browser) return;
    CefRefPtr<CefBrowserHost> host = browser->GetHost();
    if (!host) return;

    RunOnUI([host, focused = (focus != 0)]() {
        CEF_REQUIRE_UI_THREAD();
        host->SetFocus(focused);
    });
}

extern "C" CEF_API void cefwrapper_set_fullscreen(uint64 browser_or_parent, int fullscreen) {
    FullscreenCallback cb = g_fullscreen_callback.load();
    if (cb) {
        cb(browser_or_parent, fullscreen);
    }

    BrowserEntry local_copy;
    bool have_entry = false;
    uint64 target_hwnd = 0;
    {
        std::lock_guard<std::mutex> lk(g_map_mutex);
        auto it = g_map.find(browser_or_parent);
        if (it != g_map.end()) {
            it->second.fullscreen = (fullscreen != 0);
            local_copy = it->second;
            have_entry = true;
            target_hwnd = it->second.browser_hwnd ? it->second.browser_hwnd : it->second.parent_winid;
        } else {
            BrowserEntry be;
            be.parent_winid = browser_or_parent;
            be.anchor_x = 0;
            be.anchor_y = 0;
            be.fullscreen = (fullscreen != 0);
            g_map[browser_or_parent] = be;
            target_hwnd = browser_or_parent;
        }
    }
    if (!target_hwnd || cb) return;

    RunOnUI([target_hwnd, have_entry, local_copy, fullscreen]() {
        CEF_REQUIRE_UI_THREAD();
        HWND hwnd = reinterpret_cast<HWND>(static_cast<UINT_PTR>(target_hwnd));
        if (!IsWindow(hwnd)) return;
        if (have_entry) {
            HWND parent_hwnd = reinterpret_cast<HWND>(static_cast<UINT_PTR>(local_copy.parent_winid));
            if (local_copy.fullscreen) {
                SetParent(hwnd, NULL);
                LONG style = GetWindowLong(hwnd, GWL_STYLE);
                style &= ~WS_CHILD;
                style |= WS_POPUP;
                SetWindowLong(hwnd, GWL_STYLE, style);

                RECT mon = GetMonitorRectForWindow(parent_hwnd && IsWindow(parent_hwnd) ? parent_hwnd : hwnd);
                SetWindowPos(hwnd, HWND_TOPMOST, mon.left, mon.top,
                             mon.right - mon.left, mon.bottom - mon.top,
                             SWP_FRAMECHANGED | SWP_SHOWWINDOW);
                SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0,
                             SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW);
            } else {
                LONG style = GetWindowLong(hwnd, GWL_STYLE);
                style &= ~WS_POPUP;
                style |= WS_CHILD;
                SetWindowLong(hwnd, GWL_STYLE, style);

                if (parent_hwnd && IsWindow(parent_hwnd)) {
                    SetParent(hwnd, parent_hwnd);
                }
                int w = (local_copy.last_w > 0) ? local_copy.last_w : 800;
                int h = (local_copy.last_h > 0) ? local_copy.last_h : 600;
                SetWindowPos(hwnd, HWND_TOP, local_copy.anchor_x, local_copy.anchor_y, w, h,
                             SWP_NOZORDER | SWP_FRAMECHANGED | SWP_SHOWWINDOW);
            }
        } else if (fullscreen) {
            RECT mon = GetMonitorRectForWindow(hwnd);
            SetWindowPos(hwnd, HWND_TOP, mon.left, mon.top,
                         mon.right - mon.left, mon.bottom - mon.top,
                         SWP_NOZORDER | SWP_FRAMECHANGED | SWP_SHOWWINDOW);
        }
    });
}

extern "C" CEF_API int cefwrapper_is_fullscreen(uint64 browser_hwnd_or_parent) {
    std::lock_guard<std::mutex> lk(g_map_mutex);
    auto it = g_map.find(browser_hwnd_or_parent);
    if (it != g_map.end()) return it->second.fullscreen ? 1 : 0;
    for (const auto& p : g_map) {
        if (p.second.browser_hwnd == browser_hwnd_or_parent) return p.second.fullscreen ? 1 : 0;
    }
    return 0;
}
