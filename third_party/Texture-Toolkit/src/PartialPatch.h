#pragma once

#include <d3d11.h>
#include <cstdint>
#include <filesystem>
#include <string>
#include <vector>

namespace TextureToolkit
{
    struct PartialPatchRect
    {
        uint32_t x = 0;
        uint32_t y = 0;
        uint32_t w = 0;
        uint32_t h = 0;
        std::filesystem::path png_path;
        std::vector<uint8_t> bgra_pixels; // tightly packed w * h * 4
    };

    struct PartialPatchSpec
    {
        std::string name;
        std::vector<uint64_t> hashes;
        uint32_t width = 0;
        uint32_t height = 0;
        bool overlay_over_inject = false;
        std::vector<PartialPatchRect> rects;
    };

    struct PartialPatchStats
    {
        size_t total_pixels = 0;
        size_t patched_pixels = 0;
        size_t untouched_verified_pixels = 0;
        size_t png_total_bytes = 0;
    };

    class PartialPatchSet
    {
    public:
        void clear();
        bool load_from_dir(const std::filesystem::path &patch_dir);
        bool empty() const noexcept { return m_specs.empty(); }
        const std::vector<PartialPatchSpec> &specs() const noexcept { return m_specs; }

        const PartialPatchSpec *find(uint64_t hash, uint32_t width, uint32_t height) const noexcept;

        static bool is_supported_dxgi_format(DXGI_FORMAT fmt) noexcept;
        static bool apply_to_pixels(const PartialPatchSpec &spec,
                                    const void *src_pixels,
                                    uint32_t src_pitch,
                                    DXGI_FORMAT src_fmt,
                                    uint32_t width,
                                    uint32_t height,
                                    std::vector<uint8_t> &out_bgra,
                                    PartialPatchStats &out_stats,
                                    std::string &out_error);

    private:
        std::vector<PartialPatchSpec> m_specs;
    };
}
