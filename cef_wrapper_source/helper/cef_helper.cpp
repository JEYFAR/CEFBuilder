// cef_helper.cpp - Subproceso nativo minimalista de CEF (~25 KB, sin bootstrap.exe)
// Carga chrome_elf.dll antes que cef_wrapper.dll/libcef.dll para inicializar
// correctamente los hooks tempranos y el proceso GPU por hardware.
// Licensed under MIT (c) 2026 Jeyfar

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <string>

typedef int (*ExecuteProcessFn)(void* hinstance);

// Sugiere GPU dedicada en sistemas híbridos NVIDIA Optimus / AMD PowerXpress
extern "C" {
    __declspec(dllexport) DWORD NvOptimusEnablement = 0x00000001;
    __declspec(dllexport) int AmdPowerXpressRequestHighPerformance = 1;
}

static std::wstring GetExeDirectory() {
    wchar_t buf[32768] = {0};
    DWORD len = ::GetModuleFileNameW(nullptr, buf, static_cast<DWORD>(sizeof(buf) / sizeof(buf[0])));
    if (len == 0) return L".";
    std::wstring path(buf, len);
    size_t pos = path.find_last_of(L"\\/");
    return (pos == std::wstring::npos) ? L"." : path.substr(0, pos);
}

int WINAPI wWinMain(HINSTANCE hInstance, HINSTANCE, PWSTR, int) {
    const std::wstring dir = GetExeDirectory();
    ::SetDllDirectoryW(dir.c_str());

    // 1. Cargar chrome_elf.dll PRIMERO (requisito de Chromium/CEF para GPU y hooks)
    const std::wstring elf_path = dir + L"\\chrome_elf.dll";
    ::LoadLibraryW(elf_path.c_str());

    // 2. Cargar cef_wrapper.dll y delegar en CefExecuteProcess(main_args, new SimpleApp())
    const std::wstring wrapper_path = dir + L"\\cef_wrapper.dll";
    HMODULE wrapper = ::LoadLibraryW(wrapper_path.c_str());
    if (!wrapper) {
        return -1;
    }

    auto exec_fn = reinterpret_cast<ExecuteProcessFn>(
        ::GetProcAddress(wrapper, "cefwrapper_execute_process"));
    if (!exec_fn) {
        return -2;
    }

    int exit_code = exec_fn(reinterpret_cast<void*>(hInstance));
    return (exit_code >= 0) ? exit_code : 0;
}
