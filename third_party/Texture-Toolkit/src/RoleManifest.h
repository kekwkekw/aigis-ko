#pragma once

#include <cstdint>
#include <filesystem>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace TextureToolkit
{
    enum class RoleHashOrigin
    {
        None = 0,
        Vanilla,
        Legacy,
        Shared,
    };

    struct RoleEntry
    {
        std::string role;
        std::string status;
        uint32_t width = 0;
        uint32_t height = 0;
        std::string canonical_dds;
        std::vector<uint64_t> vanilla_hashes;
        std::vector<uint64_t> legacy_hashes;
        std::vector<uint64_t> shared_hashes;
        std::vector<uint64_t> all_hashes;
    };

    struct RoleHashBinding
    {
        size_t role_index = 0;
        RoleHashOrigin origin = RoleHashOrigin::None;
    };

    struct RoleTelemetrySnapshot
    {
        bool manifest_loaded = false;
        std::string manifest_path;
        size_t roles_total = 0;
        size_t confirmed_roles = 0;
        std::string profile = "MANIFEST_MISSING"; // VANILLA_KNOWN, LEGACY_KNOWN, SHARED_ONLY, MIXED_OR_PARTIAL_UNKNOWN, AWAITING_TEXTURES, MANIFEST_MISSING
        std::vector<std::string> matched_vanilla_roles;
        std::vector<std::string> matched_legacy_roles;
        std::vector<std::string> matched_shared_roles;
        std::vector<std::string> failed_roles;
        std::vector<std::string> unknown_watched_hashes;
        size_t injected_files_count = 0;
        size_t injected_active_count = 0;
        size_t failed_injections_count = 0;
        uint64_t skipped_uploads = 0;
    };

    class RoleManifest
    {
    public:
        bool load_from_file(const std::filesystem::path &path);
        void clear();

        bool loaded() const { return m_loaded; }
        const std::filesystem::path &path() const { return m_path; }
        const std::vector<RoleEntry> &roles() const { return m_roles; }

        bool lookup_hash(uint64_t hash, const RoleEntry **out_role, RoleHashOrigin *out_origin) const;
        bool is_watched_dim(uint32_t width, uint32_t height) const;

        // If a sibling hash of the same role exists in injected_files, resolve hash to it.
        std::filesystem::path resolve_alias_path(
            uint64_t hash,
            const std::unordered_map<uint64_t, std::filesystem::path> &injected_files) const;

        static bool parse_hex64(const std::string &hex, uint64_t &out);
        static std::string format_hex64(uint64_t value);
        static bool write_status_json(const std::filesystem::path &out_path, const RoleTelemetrySnapshot &snap);

    private:
        bool m_loaded = false;
        std::filesystem::path m_path;
        std::vector<RoleEntry> m_roles;
        std::unordered_map<uint64_t, RoleHashBinding> m_hash_index;
        std::unordered_set<uint64_t> m_watched_dims;
    };
}
