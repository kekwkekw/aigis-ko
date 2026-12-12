#pragma once
#include "core/tag_parser.hpp"
#include <algorithm>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace aigiskr::core::panel {
// Twentieths of a full-width advance. The original skill and passive
// descriptions use different line budgets. No changes to the translator cache.
struct Metrics { int box = 0, ascii = 12, space = 10; };
inline Metrics Measure(float box, int kr, int digit, int space) {
    if (kr < 6 || kr > 96 || digit <= 0 || digit > kr || space <= 0 || space > kr)
        return {};
    const float cells = box / kr;
    return {cells >= 10 && cells <= 24 ? int(cells * 20) - 5 : 0,
            (digit*20 + kr-1)/kr, (space*20 + kr-1)/kr};
}
struct Unit { std::string_view text; int width; };
inline bool Parse(std::string_view s, std::vector<Unit>& units, int& widest, Metrics m = {}) {
    const auto tags = ExtractProtectedTagSpans(s);
    size_t tag = 0;
    int width = 0;
    widest = 0;
    for (size_t i = 0; i < s.size();) {
        if (tag < tags.size() && tags[tag].offset == i) {
            const auto span = tags[tag++];
            auto t = s.substr(i, span.length);
            if (!t.starts_with("%c[")) return false;
            units.push_back({t, 0});
            i += t.size();
            continue;
        }
        const unsigned char c = s[i];
        if (c < 32 && c != '\n') return false;
        size_t bytes = c < 128 ? 1 : c < 0xc2 ? 0 : c < 0xe0 ? 2 : c < 0xf0 ? 3 : c < 0xf5 ? 4 : 0;
        if (!bytes || bytes > s.size()-i) return false;
        for (size_t j = 1; j < bytes; ++j) if ((s[i+j] & 0xc0) != 0x80) return false;
        auto t = s.substr(i, bytes);
        int w = c == ' ' || c == '\n' ? m.space : c < 128 ? m.ascii : t == "·" ? 10 : 20;
        units.push_back({t, w});
        width = c == '\n' ? 0 : width+w;
        widest = (std::max)(widest, width);
        i += bytes;
    }
    return true;
}
inline bool Description(std::string_view s) {
    if (s.size() < 18 || s.size() > 768 || s.find('\n') == s.npos ||
        s.find("\n\n") != s.npos || std::count(s.begin(),s.end(),'\n') > 4) return false;
    for (auto t : {"「","」","。","！","？","　","\n ","\t"})
        if (s.find(t) != s.npos) return false;
    for (auto t : {"攻撃","防御","出撃","射程","上昇","ブロック","回復","ダメージ","配置","スキル中","再使用","撤退","効果","秒間","魔法耐性"})
        if (s.find(t) != s.npos) return true;
    return false;
}
inline bool Gap(std::string_view t) { return t == " " || t == "\n"; }
inline bool Atomic(std::string_view t) {
    return t.size()==1 && std::string_view("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz.+-%/").find(t[0])!=std::string_view::npos;
}
inline bool NoStart(std::string_view t) {
    for (auto c : {"%", "％", ".", ",", ")", "】", "·", "、", "×", "）"}) if (t==c) return true;
    return false;
}
// Apply only to overflowing unit descriptions from the automatic translator.
// Keep exact values, status markup and hand-written wording untouched.
inline void Compact(std::string& text) {
    constexpr std::pair<std::string_view,std::string_view> phrases[] = {
        {"출격 인원수에 포함되지 않는다", "출격 인원 제외"},
        {"출격 인원수에 포함되지 않고", "출격 인원에서 제외되며"},
        {"공격을 실시하고", "공격하며"}, {"공격을 행한다", "공격한다"},
        {"원거리 공격을 하는 ", "원거리 공격. "},
        {"배치 할 수 없다", "배치 불가"}, {"배치할 수 없다", "배치 불가"},
        {"거듭해 배치한", "겹쳐 놓은"}, {"거듭한 아군", "겹친 아군"},
        {"파라미터", "능력치"}, {"가산하는", "더하는"},
        {"공격력과 방어력", "공격력·방어력"}, {"물리 및 마법", "물리·마법"},
        {"물리와 마법", "물리·마법"}, {"물리, 마법", "물리·마법"},
        {"초 동안 ", "초간 "}, {"일정시간 후에", "일정 시간 후"},
        {"재출격이 가능", "재출격 가능"}, {"범위 내의 적", "범위 내 적"},
        {"데미지", "피해"}, {"마법내성", "마법 내성"}, {"【소지 효과】", "【보유 효과】"}
    };
    for (auto [from,to] : phrases) {
        for (size_t pos=0; (pos=text.find(from,pos))!=text.npos; pos+=to.size())
            text.replace(pos,from.size(),to);
    }
}
// Empty result means use the unmodified translation. Keep punctuation and
// numeric expressions together. Try word boundaries first, then syllables.
inline std::string Fit(std::string_view jp, std::string_view ko, Metrics m = {}, bool automatic = false) {
    if (ko.size() > 1024 || !Description(jp) || ko.empty() || ko.find("\n\n") != ko.npos ||
        ko.find("  ")!=ko.npos || ko.find("　")!=ko.npos || Gap(ko.substr(0,1)) ||
        Gap(ko.substr(ko.size()-1))) return {};
    int native = 0, widest = 0;
    std::vector<Unit> units;
    if (!Parse(jp,units,native) || native > 425) return {};
    units.clear();
    const int limit = m.box ? (std::min)(m.box, 390) : native <= 306 ? 282 : 376;
    if (!Parse(ko,units,widest,m) || widest <= limit) return {};
    std::string compact;
    if (automatic) {
        compact = ko;
        Compact(compact);
        if (compact != ko && ValidateTagPreservation(ko,compact).valid) {
            units.clear();
            if (!Parse(compact,units,widest,m)) return {};
            if (widest <= limit && std::count(compact.begin(),compact.end(),'\n') < 5) return compact;
        }
    }
    for (bool preferWord : {true,false}) {
        std::string out;
        unsigned rows = 0;
        size_t start = 0;
        while (start < units.size() && rows < 5) {
            int used = 0;
            size_t end = start, word = start;
            for (; end < units.size(); ++end) {
                auto u = units[end];
                if (Gap(u.text)) word = end;
                if (used + u.width > limit) break;
                used += u.width;
            }
            if (end < units.size()) {
                if (preferWord && word > start) end = word;
                while (end > start && (!units[end-1].width ||
                       NoStart(units[end].text) || units[end-1].text == "(" ||
                       (Atomic(units[end-1].text) && Atomic(units[end].text)))) --end;
            }
            if (end == start) break;
            if (rows++) out += '\n';
            for (; start < end; ++start)
                if (!Gap(units[start].text)) out += units[start].text;
                else if (start+1 < end) out += ' ';
            while (start < units.size() && Gap(units[start].text)) ++start;
        }
        if (start == units.size() && ValidateTagPreservation(ko,out).valid) return out;
    }
    return {};
}
} // namespace aigiskr::core::panel
