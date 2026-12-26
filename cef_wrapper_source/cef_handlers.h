// CEF Handler declarations for cef_wrapper
// Licensed under MIT (c) 2026 Jeyfar
#pragma once

#include "wrapper_state.h"

#include "include/cef_client.h"
#include "include/cef_context_menu_handler.h"
#include "include/cef_display_handler.h"
#include "include/cef_download_handler.h"
#include "include/cef_keyboard_handler.h"
#include "include/cef_life_span_handler.h"
#include "include/cef_load_handler.h"
#include "include/cef_request_handler.h"
#include "include/cef_scheme.h"

class SimpleApp : public CefApp, public CefBrowserProcessHandler {
public:
    SimpleApp() = default;
    CefRefPtr<CefBrowserProcessHandler> GetBrowserProcessHandler() override { return this; }
    void OnBeforeCommandLineProcessing(const CefString& process_type,
                                       CefRefPtr<CefCommandLine> command_line) override;
    void OnRegisterCustomSchemes(CefRawPtr<CefSchemeRegistrar> registrar) override;
    void OnBeforeChildProcessLaunch(CefRefPtr<CefCommandLine> command_line) override;
    void OnContextInitialized() override;
    bool OnAlreadyRunningAppRelaunch(CefRefPtr<CefCommandLine> command_line,
                                     const CefString& current_directory) override;
    IMPLEMENT_REFCOUNTING(SimpleApp);
};

CefRefPtr<CefSchemeHandlerFactory> CreateCustomSchemeFactory(const std::string& scheme);

class SimpleLifeSpanHandler : public CefLifeSpanHandler {
public:
    explicit SimpleLifeSpanHandler(uint64 parent_winid) : parent_winid_(parent_winid) {}

    bool OnBeforePopup(CefRefPtr<CefBrowser> browser,
                       CefRefPtr<CefFrame> frame,
                       int popup_id,
                       const CefString& target_url,
                       const CefString& target_frame_name,
                       WindowOpenDisposition target_disposition,
                       bool user_gesture,
                       const CefPopupFeatures& popupFeatures,
                       CefWindowInfo& windowInfo,
                       CefRefPtr<CefClient>& client,
                       CefBrowserSettings& settings,
                       CefRefPtr<CefDictionaryValue>& extra_info,
                       bool* no_javascript_access) override;
    void OnAfterCreated(CefRefPtr<CefBrowser> browser) override;
    bool DoClose(CefRefPtr<CefBrowser> browser) override;
    void OnBeforeClose(CefRefPtr<CefBrowser> browser) override;

private:
    uint64 parent_winid_;
    IMPLEMENT_REFCOUNTING(SimpleLifeSpanHandler);
};

class SimpleClient : public CefClient {
public:
    explicit SimpleClient(CefRefPtr<SimpleLifeSpanHandler> life);

    CefRefPtr<CefLifeSpanHandler> GetLifeSpanHandler() override { return life_; }
    CefRefPtr<CefDisplayHandler> GetDisplayHandler() override { return display_; }
    CefRefPtr<CefLoadHandler> GetLoadHandler() override { return load_handler_; }
    CefRefPtr<CefKeyboardHandler> GetKeyboardHandler() override { return keyboard_handler_; }
    CefRefPtr<CefRequestHandler> GetRequestHandler() override { return request_handler_; }
    CefRefPtr<CefContextMenuHandler> GetContextMenuHandler() override { return context_menu_handler_; }
    CefRefPtr<CefDownloadHandler> GetDownloadHandler() override { return download_handler_; }

private:
    CefRefPtr<SimpleLifeSpanHandler> life_;
    CefRefPtr<CefDisplayHandler> display_;
    CefRefPtr<CefLoadHandler> load_handler_;
    CefRefPtr<CefKeyboardHandler> keyboard_handler_;
    CefRefPtr<CefRequestHandler> request_handler_;
    CefRefPtr<CefContextMenuHandler> context_menu_handler_;
    CefRefPtr<CefDownloadHandler> download_handler_;
    IMPLEMENT_REFCOUNTING(SimpleClient);
};
