#include "core/tag_parser.hpp"

#include <algorithm>
#include <cctype>
#include <cstdio>
#include <sstream>

namespace aigiskr::core {

namespace {

bool IsDigit(char c) noexcept {
    return c >= '0' && c <= '9';
}

bool IsPrintfFlag(char c) noexcept {
    return c == '-' || c == '+' || c == '0';
}

bool IsPrintfSpecifier(char c) noexcept {
    switch (c) {
        case 'd':
        case 'i':
        case 'u':
        case 'o':
        case 'x':
        case 'X':
        case 'f':
        case 'F':
        case 'e':
        case 'E':
        case 'g':
        case 'G':
        case 'c':
        case 's':
        case 'p':
            return true;
        default:
            return false;
    }
}

bool IsEngineStyleTagCode(char c) noexcept {
    // ALTextDraw::parseControlCode (0xAEEF30) handles %c[...], %r[...], %h[...], %l[...]
    // (%s[...] is intentionally excluded so printf "%s[%d]" stays Parameter+Parameter).
    return c == 'c' || c == 'r' || c == 'h' || c == 'l';
}

bool IsKnownEngineAngleTag(std::string_view inner) noexcept {
    // Uppercase ASCII tag names / underscores / digits like <TIME>, <ATK>, <HERO_POW>
    if (inner.empty()) {
        return false;
    }
    for (char c : inner) {
        const unsigned char uc = static_cast<unsigned char>(c);
        if (!((uc >= 'A' && uc <= 'Z') || (uc >= '0' && uc <= '9') || uc == '_')) {
            return false;
        }
    }
    return true;
}

}  // namespace

std::string NormalizeLineEndings(std::string_view input) {
    if (input.find('\r') == std::string_view::npos) {
        return std::string(input);
    }
    std::string out;
    out.reserve(input.size());
    for (size_t i = 0; i < input.size(); ++i) {
        if (input[i] == '\r') {
            if (i + 1 < input.size() && input[i + 1] == '\n') {
                continue;
            }
            out.push_back('\n');
        } else {
            out.push_back(input[i]);
        }
    }
    return out;
}

TagKind ClassifyTag(std::string_view token) {
    if (token == "%%") {
        return TagKind::Literal;
    }
    if (token.size() >= 4 && token[0] == '%' && IsEngineStyleTagCode(token[1]) && token[2] == '[' && token.back() == ']') {
        return TagKind::Style;
    }
    if (token.size() >= 3 && token.front() == '<' && token.back() == '>') {
        const std::string_view inner = token.substr(1, token.size() - 2);
        return IsKnownEngineAngleTag(inner) ? TagKind::EngineControl : TagKind::UnknownTag;
    }
    if (token.size() >= 3 && token.front() == '[' && token.back() == ']') {
        return TagKind::Parameter;
    }
    if (token.size() >= 2 && token.front() == '%' && IsPrintfSpecifier(token.back())) {
        return TagKind::Parameter;
    }
    return TagKind::UnknownTag;
}

std::vector<ProtectedTagSpan> ExtractProtectedTagSpans(std::string_view text) {
    std::vector<ProtectedTagSpan> spans;
    const size_t n = text.size();

    for (size_t i = 0; i < n;) {
        const char ch = text[i];

        // 1. Engine style/control bracket tag: %c[...], %r[...], %h[...], %l[...]
        if (ch == '%' && i + 2 < n && IsEngineStyleTagCode(text[i + 1]) && text[i + 2] == '[') {
            const size_t close = text.find(']', i + 3);
            if (close != std::string_view::npos) {
                const size_t nl = text.find('\n', i + 3);
                if (nl == std::string_view::npos || close < nl) {
                    const size_t len = close - i + 1;
                    spans.push_back({i, len, ClassifyTag(text.substr(i, len))});
                    i = close + 1;
                    continue;
                }
            }
        }

        // 2. Escaped literal percent %%
        // Guard: if immediately followed by an engine style tag (%c[, %r[, %h[, %l[), treat the first '%'
        // as an ordinary percent sign (e.g. "+5%%c[ffffff]") so the second '%' starts the style tag.
        if (ch == '%' && i + 1 < n && text[i + 1] == '%') {
            if (i + 3 < n && IsEngineStyleTagCode(text[i + 2]) && text[i + 3] == '[') {
                ++i;
                continue;
            }
            spans.push_back({i, 2, TagKind::Literal});
            i += 2;
            continue;
        }

        // 3. Printf format specifier: %(?:[-+0]*(?:\d+)?(?:\.\d+)?)[spec]
        // Note: intentionally forbid spaces after '%' so "50% 상승" or "% 減少" is never misparsed.
        if (ch == '%' && i + 1 < n) {
            size_t j = i + 1;
            while (j < n && IsPrintfFlag(text[j])) {
                ++j;
            }
            while (j < n && IsDigit(text[j])) {
                ++j;
            }
            if (j < n && text[j] == '.') {
                ++j;
                while (j < n && IsDigit(text[j])) {
                    ++j;
                }
            }
            // Optional single length modifier ('l' or 'h')
            if (j < n && (text[j] == 'l' || text[j] == 'h')) {
                ++j;
            }
            if (j < n && IsPrintfSpecifier(text[j])) {
                // Reject "%c" not followed by '[' only if clearly prose? Actually "%c" alone can exist;
                // "%c[...]" was handled above. Safe unless followed directly by ASCII letters.
                const bool trailingAlpha = (j + 1 < n && std::isalpha(static_cast<unsigned char>(text[j + 1])));
                if (!trailingAlpha) {
                    spans.push_back({i, j - i + 1, TagKind::Parameter});
                    i = j + 1;
                    continue;
                }
            }
        }

        // 4. Angle bracket tag <...> (single line, non-empty, ASCII-only so Japanese glosses like 雷鎚<トールハンマー> translate)
        if (ch == '<') {
            const size_t close = text.find('>', i + 1);
            if (close != std::string_view::npos && close > i + 1) {
                const std::string_view inner = text.substr(i + 1, close - i - 1);
                bool allAscii = true;
                for (char ic : inner) {
                    const unsigned char uic = static_cast<unsigned char>(ic);
                    if (uic < 0x20u || uic > 0x7Eu || ic == '<') {
                        allAscii = false;
                        break;
                    }
                }
                if (allAscii) {
                    const size_t len = close - i + 1;
                    spans.push_back({i, len, ClassifyTag(text.substr(i, len))});
                    i = close + 1;
                    continue;
                }
            }
        }

        // 5. Square bracket parameter tag [...] (single line, non-empty, ASCII-only so Japanese prefixes like [絢爛]柳川城 translate)
        if (ch == '[') {
            const size_t close = text.find(']', i + 1);
            if (close != std::string_view::npos && close > i + 1) {
                const std::string_view inner = text.substr(i + 1, close - i - 1);
                bool allAscii = true;
                for (char ic : inner) {
                    const unsigned char uic = static_cast<unsigned char>(ic);
                    if (uic < 0x20u || uic > 0x7Eu || ic == '[') {
                        allAscii = false;
                        break;
                    }
                }
                if (allAscii) {
                    const size_t len = close - i + 1;
                    spans.push_back({i, len, ClassifyTag(text.substr(i, len))});
                    i = close + 1;
                    continue;
                }
            }
        }

        ++i;
    }

    return spans;
}

std::vector<ProtectedTag> ExtractProtectedTags(std::string_view text) {
    const auto spans = ExtractProtectedTagSpans(text);
    std::vector<ProtectedTag> tags;
    tags.reserve(spans.size());
    for (const auto& s : spans) {
        tags.push_back({s.kind, std::string(text.substr(s.offset, s.length))});
    }
    return tags;
}

MaskedText MaskProtectedTags(std::string_view text) {
    MaskedText result;
    const auto spans = ExtractProtectedTagSpans(text);
    if (spans.empty()) {
        result.masked.assign(text);
        return result;
    }

    result.masked.reserve(text.size() + spans.size() * 16);
    result.tokens.reserve(spans.size());
    size_t cursor = 0;
    for (size_t idx = 0; idx < spans.size(); ++idx) {
        const auto& sp = spans[idx];
        result.masked.append(text.substr(cursor, sp.offset - cursor));
        char sentinel[32];
        const int n = std::snprintf(sentinel, sizeof(sentinel), "__AIGIS_TAG_%04zu__", idx);
        if (n > 0) {
            result.masked.append(sentinel, static_cast<size_t>(n));
        }
        result.tokens.push_back({sp.kind, std::string(text.substr(sp.offset, sp.length))});
        cursor = sp.offset + sp.length;
    }
    result.masked.append(text.substr(cursor));
    return result;
}

bool RestoreProtectedTags(std::string_view translatedMasked,
                          const std::vector<ProtectedTag>& tokens,
                          std::string& outRestored,
                          std::string* reasonOut) {
    static constexpr std::string_view kPrefix = "__AIGIS_TAG_";
    static constexpr std::string_view kSuffix = "__";

    outRestored.clear();
    outRestored.reserve(translatedMasked.size() + tokens.size() * 8);
    std::vector<size_t> counts(tokens.size(), 0);

    size_t pos = 0;
    while (pos < translatedMasked.size()) {
        const size_t hit = translatedMasked.find(kPrefix, pos);
        if (hit == std::string_view::npos) {
            outRestored.append(translatedMasked.substr(pos));
            break;
        }
        outRestored.append(translatedMasked.substr(pos, hit - pos));

        const size_t digitsStart = hit + kPrefix.size();
        size_t digitsEnd = digitsStart;
        while (digitsEnd < translatedMasked.size() && IsDigit(translatedMasked[digitsEnd])) {
            ++digitsEnd;
        }
        if (digitsEnd == digitsStart ||
            digitsEnd + kSuffix.size() > translatedMasked.size() ||
            translatedMasked.substr(digitsEnd, kSuffix.size()) != kSuffix) {
            if (reasonOut) *reasonOut = "malformed_sentinel";
            return false;
        }

        size_t idx = 0;
        for (size_t k = digitsStart; k < digitsEnd; ++k) {
            idx = idx * 10 + static_cast<size_t>(translatedMasked[k] - '0');
            if (idx >= tokens.size() && tokens.empty()) {
                if (reasonOut) *reasonOut = "unexpected_sentinel_for_untagged_source";
                return false;
            }
        }
        if (idx >= tokens.size()) {
            if (reasonOut) *reasonOut = "sentinel_index_out_of_range";
            return false;
        }
        if (++counts[idx] > 1) {
            if (reasonOut) *reasonOut = "duplicate_sentinel_in_translation";
            return false;
        }

        outRestored.append(tokens[idx].token);
        pos = digitsEnd + kSuffix.size();
    }

    for (size_t i = 0; i < counts.size(); ++i) {
        if (counts[i] != 1) {
            if (reasonOut) *reasonOut = "missing_sentinel_in_translation";
            return false;
        }
    }
    return true;
}

TagValidationResult ValidateTagPreservation(std::string_view source, std::string_view candidate) {
    TagValidationResult res;
    res.sourceTags = ExtractProtectedTags(source);
    res.candidateTags = ExtractProtectedTags(candidate);

    if (res.sourceTags.empty() && res.candidateTags.empty()) {
        res.valid = true;
        return res;
    }

    // Each control delimits a scope. Only named arguments commute within it.
    auto signature = [](std::string_view text) {
        std::vector<std::string> result, named, neutral;
        bool styled = false, content = false;
        size_t pos = 0;
        auto finish = [&] {
            std::sort(named.begin(), named.end());
            result.insert(result.end(), named.begin(), named.end());
            named.clear();
            if (styled) result.emplace_back(content ? "filled" : "empty");
            content = false;
        };
        for (const auto& span : ExtractProtectedTagSpans(text)) {
            content |= text.substr(pos, span.offset - pos).find_first_not_of(" \r\n\t") != std::string_view::npos;
            const auto token = text.substr(span.offset, span.length);
            pos = span.offset + span.length;
            if ((span.kind == TagKind::Parameter && token.front() == '[') ||
                span.kind == TagKind::EngineControl) {
                (styled ? named : neutral).emplace_back(token);
                content = true;
            } else {
                if (span.kind == TagKind::Style ||
                    span.kind == TagKind::UnknownTag) {
                    finish();
                    // Default white closes a color run. Other effects must stay scoped.
                    if (span.kind == TagKind::Style) styled = token != "%c[ffffff]";
                } else {
                    content = true;
                }
                result.emplace_back(token);
            }
        }
        content |= text.substr(pos).find_first_not_of(" \r\n\t") != std::string_view::npos;
        finish();
        std::sort(neutral.begin(), neutral.end());
        result.emplace_back("neutral");
        result.insert(result.end(), neutral.begin(), neutral.end());
        return result;
    };
    res.valid = signature(source) == signature(candidate);
    if (!res.valid) res.reason = "tag_order_or_scope_mismatch";
    return res;
}

const char* TagKindName(TagKind kind) {
    switch (kind) {
        case TagKind::Literal: return "TAG_LITERAL";
        case TagKind::Parameter: return "TAG_PARAMETER";
        case TagKind::Style: return "TAG_STYLE";
        case TagKind::EngineControl: return "TAG_ENGINE_CONTROL";
        default: return "UNKNOWN_TAG";
    }
}

}  // namespace aigiskr::core
