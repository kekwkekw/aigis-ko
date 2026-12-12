// SPDX-License-Identifier: AGPL-3.0-only
#pragma once
#include <cstdio>
#include <string>

namespace aigiskr::hdtrans_host {

// The client can invalidate stale rows before starting the worker. Keep this
// small, bounded read identical to the version returned by the host handshake.
inline std::string ReadDictsRawVersion(const std::wstring& dataDir) {
    const std::wstring txtPath = dataDir + L"\\dicts.txt";
    FILE* f = nullptr;
    if (_wfopen_s(&f, txtPath.c_str(), L"rb") != 0 || !f) {
        return {};
    }
    char buf[128] = {};
    const size_t n = std::fread(buf, 1, sizeof(buf) - 1, f);
    std::fclose(f);
    std::string ver(buf, n);
    while (!ver.empty() && (ver.back() == '\r' || ver.back() == '\n' || ver.back() == ' ')) {
        ver.pop_back();
    }
    return ver;
}

}  // namespace aigiskr::hdtrans_host
