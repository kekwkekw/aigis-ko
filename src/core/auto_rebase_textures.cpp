#include "core/auto_rebase_textures.hpp"
#include <windows.h>
#include <filesystem>
namespace aigiskr::core {
std::string StartTextureWorker(const std::wstring& gameDir) {
    namespace fs = std::filesystem;
    if (gameDir.empty()) return "missing_root";
    const auto root = fs::path(gameDir);
    const auto exe = root / L"scripts/AigisKR/bin/AigisKR.TextureUpdate.exe";
    std::error_code ec;
    if (!fs::is_regular_file(exe, ec)) return "missing_worker";
    for (auto name : {L"recipes.json", L"bindings.json"})
        if (!fs::is_regular_file(root / L"TT/rebase_bank" / name, ec)) return "missing_rules";
    std::wstring cmd = L"\"" + exe.wstring() + L"\" --watch " + std::to_wstring(GetCurrentProcessId());
    STARTUPINFOW si{sizeof(si)};
    PROCESS_INFORMATION pi{};
    if (!CreateProcessW(exe.c_str(), cmd.data(), nullptr, nullptr, FALSE,
                        CREATE_NO_WINDOW | BELOW_NORMAL_PRIORITY_CLASS, nullptr, root.c_str(), &si, &pi))
        return "launch_error=" + std::to_string(GetLastError());
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return "started_pid=" + std::to_string(pi.dwProcessId);
}
}
