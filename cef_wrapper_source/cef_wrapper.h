// Public C ABI for cef_wrapper.dll
// Licensed under MIT (c) 2026 Jeyfar
#pragma once

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#ifndef CEF_API
#  ifdef _WIN32
#    define CEF_API __declspec(dllexport)
#  else
#    define CEF_API
#  endif
#endif

typedef unsigned long long cefw_uint64;

// --- Callback signatures ---
typedef void (*FullscreenCallback)(cefw_uint64 browser_id, int is_fullscreen);
typedef void (*FaviconCallback)(cefw_uint64 browser_id, const uint8_t* bgra_data, int width, int height);
typedef void (*LoadingStateCallback)(cefw_uint64 browser_id, int is_loading);
typedef void (*PopupCallback)(cefw_uint64 browser_id, const char* url);
typedef void (*TitleCallback)(cefw_uint64 browser_id, const char* title);
typedef void (*AddressCallback)(cefw_uint64 browser_id, const char* url);
typedef void (*KeyEventCallback)(cefw_uint64 browser_id, int windows_key_code, int modifiers);
typedef void (*ContextMenuCallback)(
    cefw_uint64 browser_id,
    int x, int y,
    const char* link_url,
    const char* src_url,
    const char* selection_text,
    int is_editable,
    int can_go_back,
    int can_go_forward);
typedef void (*DownloadStartCallback)(
    cefw_uint64 browser_id,
    uint32_t download_id,
    const char* url,
    const char* suggested_name,
    int64_t total_bytes);
typedef void (*DownloadProgressCallback)(
    cefw_uint64 browser_id,
    uint32_t download_id,
    const char* full_path,
    int64_t received_bytes,
    int64_t total_bytes,
    int percent,
    int is_in_progress,
    int is_complete,
    int is_canceled);
typedef void (*SchemeResponseWriter)(
    void* ctx,
    int status_code,
    const char* mime_type,
    const uint8_t* data,
    int data_len);
typedef int (*SchemeRequestCallback)(
    const char* method,
    const char* url,
    const uint8_t* post_data,
    int post_len,
    SchemeResponseWriter write_response,
    void* ctx);
typedef void* (*SchemeStreamOpenCallback)(
    const char* method,
    const char* url,
    const uint8_t* post_data,
    int post_len,
    int* out_status_code,
    char* out_mime_type,
    int mime_buf_len,
    int64_t* out_content_length);
typedef int (*SchemeStreamReadCallback)(
    void* stream_handle,
    uint8_t* out_buf,
    int max_bytes);
typedef void (*SchemeStreamCloseCallback)(
    void* stream_handle);

// --- Lifecycle ---
CEF_API int         cefwrapper_initialize(const wchar_t* cache_path, const wchar_t* locale, int argc, const wchar_t** argv);
CEF_API void        cefwrapper_do_message_loop_work(void);
CEF_API void        cefwrapper_shutdown(void);
CEF_API const char* cefwrapper_get_version(void);
CEF_API void        cefwrapper_set_subprocess_path(const wchar_t* exe_path);
CEF_API int         cefwrapper_execute_process(void* hinstance);

// --- Browser management ---
CEF_API int         cefwrapper_create_browser(cefw_uint64 parent_win_id, const char* url, int w, int h);
CEF_API int         cefwrapper_create_browser_ex(cefw_uint64 parent_win_id, int x, int y, int w, int h, const char* url);
CEF_API void        cefwrapper_destroy_browser(cefw_uint64 browser_or_parent_winid);
CEF_API cefw_uint64 cefwrapper_get_browser_hwnd(cefw_uint64 parent_win_id);

// --- Windowing ---
CEF_API int  cefwrapper_resize_browser(cefw_uint64 browser_or_parent_winid, int w, int h);
CEF_API void cefwrapper_set_fullscreen(cefw_uint64 browser_or_parent, int fullscreen);
CEF_API void cefwrapper_set_focus(cefw_uint64 browser_hwnd_or_parent, int focus);
CEF_API int  cefwrapper_is_fullscreen(cefw_uint64 browser_hwnd_or_parent);

// --- Navigation & state ---
CEF_API const char* cefwrapper_get_title(cefw_uint64 browser_hwnd_or_parent);
CEF_API const char* cefwrapper_get_url(cefw_uint64 browser_hwnd_or_parent);
CEF_API void        cefwrapper_set_url(cefw_uint64 browser_hwnd_or_parent, const char* url);
CEF_API void        cefwrapper_reload(cefw_uint64 browser_hwnd_or_parent);
CEF_API void        cefwrapper_reload_ignore_cache(cefw_uint64 browser_hwnd_or_parent);
CEF_API void        cefwrapper_stop_load(cefw_uint64 browser_hwnd_or_parent);
CEF_API void        cefwrapper_GoBack(cefw_uint64 browser_hwnd_or_parent);
CEF_API void        cefwrapper_GoForward(cefw_uint64 browser_hwnd_or_parent);
CEF_API int         cefwrapper_can_go_back(cefw_uint64 browser_hwnd_or_parent);
CEF_API int         cefwrapper_can_go_forward(cefw_uint64 browser_hwnd_or_parent);
CEF_API const char* cefwrapper_get_navigation_entries(cefw_uint64 browser_hwnd_or_parent);
CEF_API int         cefwrapper_is_loading(cefw_uint64 browser_hwnd_or_parent);

// --- Scripting & frame actions ---
CEF_API void cefwrapper_ExecuteJavaScript(cefw_uint64 browser_hwnd_or_parent, const char* script, const char* frame_name);
CEF_API void cefwrapper_undo(cefw_uint64 browser_hwnd_or_parent);
CEF_API void cefwrapper_redo(cefw_uint64 browser_hwnd_or_parent);
CEF_API void cefwrapper_cut(cefw_uint64 browser_hwnd_or_parent);
CEF_API void cefwrapper_copy(cefw_uint64 browser_hwnd_or_parent);
CEF_API void cefwrapper_paste(cefw_uint64 browser_hwnd_or_parent);
CEF_API void cefwrapper_delete(cefw_uint64 browser_hwnd_or_parent);
CEF_API void cefwrapper_select_all(cefw_uint64 browser_hwnd_or_parent);
CEF_API void cefwrapper_view_source(cefw_uint64 browser_hwnd_or_parent);
CEF_API void cefwrapper_print(cefw_uint64 browser_hwnd_or_parent);

// --- Downloads ---
CEF_API void cefwrapper_set_download_dir(const wchar_t* dir_path);
CEF_API void cefwrapper_cancel_download(uint32_t download_id);

// --- Custom URL schemes (call before cefwrapper_initialize) ---
CEF_API int  cefwrapper_register_scheme(const char* scheme_name, SchemeRequestCallback callback);
CEF_API int  cefwrapper_register_scheme_stream(
    const char* scheme_name,
    SchemeStreamOpenCallback on_open,
    SchemeStreamReadCallback on_read,
    SchemeStreamCloseCallback on_close);
CEF_API void cefwrapper_set_scheme_cors(const char* scheme_name, const char* allowed_origins);

// --- Callback registration ---
CEF_API void cefwrapper_set_fullscreen_callback(FullscreenCallback callback);
CEF_API void cefwrapper_set_favicon_callback(FaviconCallback callback);
CEF_API void cefwrapper_set_loading_callback(LoadingStateCallback callback);
CEF_API void cefwrapper_set_popup_callback(PopupCallback callback);
CEF_API void cefwrapper_set_title_callback(TitleCallback callback);
CEF_API void cefwrapper_set_address_callback(AddressCallback callback);
CEF_API void cefwrapper_set_key_callback(KeyEventCallback callback);
CEF_API void cefwrapper_set_context_menu_callback(ContextMenuCallback callback);
CEF_API void cefwrapper_set_download_start_callback(DownloadStartCallback callback);
CEF_API void cefwrapper_set_download_progress_callback(DownloadProgressCallback callback);

#ifdef __cplusplus
}
#endif
