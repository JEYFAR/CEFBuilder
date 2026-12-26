// Internal shared state for cef_wrapper
// Licensed under MIT (c) 2026 Jeyfar
#pragma once

#define WIN32_LEAN_AND_MEAN
#define NOMINMAX

#include <windows.h>
#include <atomic>
#include <functional>
#include <mutex>
#include <string>
#include <unordered_map>
#include <vector>

#include "include/cef_app.h"
#include "include/cef_browser.h"
#include "include/cef_download_handler.h"
#include "include/cef_frame.h"
#include "include/cef_task.h"
#include "include/wrapper/cef_helpers.h"

#include "cef_wrapper.h"

using uint64 = cefw_uint64;

constexpr int kMenuIdOpenLinkNewTab = MENU_ID_USER_FIRST + 1;

struct BrowserEntry {
    CefRefPtr<CefBrowser> browser;
    uint64 browser_hwnd = 0;
    uint64 parent_winid = 0;
    int anchor_x = 0;
    int anchor_y = 0;
    int last_w = 0;
    int last_h = 0;
    bool fullscreen = false;
    bool is_loading = false;
    bool can_go_back = false;
    bool can_go_forward = false;
    bool closing = false;
    std::string title;
    std::string url;
};

// Shared globals
extern std::unordered_map<uint64, BrowserEntry> g_map;
extern std::mutex g_map_mutex;
extern std::unordered_map<uint32_t, CefRefPtr<CefDownloadItemCallback>> g_active_downloads;
extern std::mutex g_downloads_mutex;
struct StreamSchemeCallbacks {
    SchemeStreamOpenCallback  on_open  = nullptr;
    SchemeStreamReadCallback  on_read  = nullptr;
    SchemeStreamCloseCallback on_close = nullptr;
};

extern std::wstring g_download_dir;
extern std::mutex g_download_dir_mutex;
extern std::unordered_map<std::string, SchemeRequestCallback> g_scheme_handlers;
extern std::unordered_map<std::string, StreamSchemeCallbacks> g_stream_scheme_handlers;
extern std::unordered_map<std::string, std::string> g_scheme_cors_origins;
extern std::mutex g_scheme_mutex;
extern std::vector<std::string> g_extra_switches;
extern std::mutex g_switches_mutex;

extern CefRefPtr<CefApp> g_app;
extern std::atomic<bool> g_cef_initialized;
extern std::atomic<bool> g_shutting_down;
extern std::atomic<int> g_alive_browsers;
extern std::atomic<int> g_pending_creates;

// Atomic callbacks
extern std::atomic<FullscreenCallback>       g_fullscreen_callback;
extern std::atomic<FaviconCallback>          g_favicon_callback;
extern std::atomic<LoadingStateCallback>     g_loading_callback;
extern std::atomic<PopupCallback>            g_popup_callback;
extern std::atomic<TitleCallback>            g_title_callback;
extern std::atomic<AddressCallback>          g_address_callback;
extern std::atomic<KeyEventCallback>         g_key_callback;
extern std::atomic<ContextMenuCallback>      g_context_menu_callback;
extern std::atomic<DownloadStartCallback>    g_download_start_callback;
extern std::atomic<DownloadProgressCallback> g_download_progress_callback;

// Task helper
class LambdaTask : public CefTask {
public:
    explicit LambdaTask(std::function<void()> fn) : fn_(std::move(fn)) {}
    void Execute() override {
        if (fn_) fn_();
    }
private:
    std::function<void()> fn_;
    IMPLEMENT_REFCOUNTING(LambdaTask);
};

// Utility helpers
HMODULE GetThisModuleHandle();
uint64 FindTargetId(CefRefPtr<CefBrowser> browser);
CefRefPtr<CefBrowser> FindBrowser(uint64 browser_or_parent);
void DecrementAtomicPositive(std::atomic<int>& counter);
void RunOnUI(std::function<void()> fn);
void RunFrameAction(uint64 browser_hwnd_or_parent, std::function<void(CefRefPtr<CefFrame>)> action);
void ClearAllCallbacks();
