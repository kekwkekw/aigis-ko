#pragma once
#include <string>
namespace aigiskr::core {
// Success only means that Windows created the worker. The result lives in TT/texture_update.json.
std::string StartTextureWorker(const std::wstring& gameDir);
}
