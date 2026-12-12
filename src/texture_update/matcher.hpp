#pragma once
#include "formats.hpp"
#include <sstream>
namespace akr {
inline bool hexId(string_view value,size_t length){
    return value.size()==length && value.find_first_not_of("0123456789abcdefABCDEF")==string::npos;
}
inline Rect rect(const Json& j){
    auto& a=j.arrVal;check(a.size()==4,"rectangle");
    return {unsigned(a[0].numVal),unsigned(a[1].numVal),unsigned(a[2].numVal),unsigned(a[3].numVal)};
}
inline string slot(unsigned id,unsigned frame){return to_string(id)+":"+to_string(frame);}
inline string jsonArray(const vector<string>& rows){
    string text="[";
    for(auto& row:rows){if(text.size()>1)text+=',';text+=row;}
    return text+"]";
}
inline string field(const Json& j,string_view name){return at(j,name).strVal;}
inline string ruleId(const Json& j){
    return field(j,"member")+"#"+slot(unsigned(at(j,"tid").numVal),unsigned(at(j,"seq").numVal));
}
// A palette remap must preserve the entire equality partition of visible pixels,
// including every digit and the alpha silhouette. No average-distance acceptance.
inline bool paletteMatch(const Image& cur,const Json& rule){
    const string& ref=at(rule,"palette").strVal;
    map<uint32_t,unsigned> ids;
    Bytes pattern;pattern.reserve(cur.pix.size()/2);
    auto nib=[](char c){return c<='9'?c-'0':10+c-'a';};
    for(size_t i=0;i<cur.pix.size();i+=4){
        uint32_t c=cur.pix[i+3]?u32(cur.pix,i):0;
        auto [it,fresh]=ids.emplace(c,unsigned(ids.size()));
        size_t k=it->second;
        if(fresh){
            if(k*8+8>ref.size() || k>=65536)return false;
            for(int j=0;j<4;++j){
                size_t off=k*8+j*2;
                int v=nib(ref[off])*16+nib(ref[off+1]);
                if(abs(int((c>>(j*8))&255)-v)>(j==3?0:8))return false;
            }
        }
        pattern.push_back(uint8_t(k));pattern.push_back(uint8_t(k>>8));
    }
    return ids.size()*8==ref.size() && sha(pattern)==field(rule,"structure");
}
struct Bank {
    fs::path root;
    Json recipes,bindings;
    string generation;
    map<string,string> files;
    map<string,Image> loaded;
    map<string,const Json*> aliases,parts;
    map<string,vector<const Json*>> regions;
    set<pair<unsigned,unsigned>> shapes;
    set<string> watched;
    template<class Digest>
    Bank(fs::path dir,Digest&& digest):root(dir){
        auto r=read(root/"recipes.json"),s=read(root/"bindings.json");
        recipes=parse(r);bindings=parse(s);
        check(at(bindings,"schema").numVal==1,"bindings version");
        auto add=[&](string name){
            check(name.starts_with("frames/")&&name.ends_with(".png") &&
                name.find_first_not_of("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_-.",7)==string::npos,"bank path");
            if(!files.contains(name))files[name]=digest(root/name);
        };
        for(auto& [k,v]:at(recipes,"exact_bank").objVal){
            check(hexId(k,64),"bank key");add(field(v,"png"));
            if(auto size=v.Find("size")){
                check(size->arrVal.size()==2,"bank dimensions");
                shapes.emplace(unsigned(size->arrVal[0].numVal),unsigned(size->arrVal[1].numVal));
            }else shapes.emplace(unsigned(at(v,"w").numVal),unsigned(at(v,"h").numVal));
        }
        for(auto& a:at(recipes,"watch_atlases").arrVal){
            string rel=a.Find("rel_path")?field(a,"rel_path"):".cache/"+field(a,"cache_key");
            watched.insert(rel);
        }
        for(auto& rule:at(recipes,"partial_rules").arrVal){
            add(field(rule,"png"));if(rule.Find("anchor_png"))add(field(rule,"anchor_png"));
            parts[field(rule,"name")]=&rule;
        }
        for(auto& a:at(bindings,"aliases").arrVal){
            at(at(recipes,"exact_bank"),field(a,"ref"));
            check(aliases.emplace(ruleId(a),&a).second,"ambiguous alias");
        }
        for(auto& a:at(bindings,"regions").arrVal){
            check(parts.contains(field(a,"name")),"missing rule");regions[ruleId(a)].push_back(&a);
        }
        wchar_t exe[32768];auto n=GetModuleFileNameW(nullptr,exe,32768);
        check(n && n<32768,"worker path");
        string input=sha(read(exe))+sha(r)+sha(s);
        for(auto& [p,h]:files)input+=p+":"+h+"\n";
        generation=sha(bytesOf(input));
    }
    const Image& load(const string& path){
        if(!loaded.contains(path)){
            auto raw=read(root/path);check(sha(raw)==files.at(path),"bank changed");
            loaded.emplace(path,png(raw));
        }
        return loaded.at(path);
    }
};
struct Output {
    vector<string> decisions,images;
    unsigned hits=0,pending=0,partial=0;
    string json()const{
        return "{\"hits\":"+to_string(hits)+",\"review\":"+to_string(pending)+",\"partial\":"+to_string(partial)+
            ",\"images\":"+jsonArray(images)+",\"slots\":"+jsonArray(decisions)+"}";
    }
};
struct Composition {
    const Image& source;
    Image result;
    Bytes mask;
    explicit Composition(const Image& im):source(im),result(im),mask(im.w*im.h){}
    void put(Rect r,const Image& patch){
        check(r.inside(source.w,source.h)&&patch.w==r.w&&patch.h==r.h,"patch bounds");
        for(unsigned y=0;y<r.h;++y)for(unsigned x=0;x<r.w;++x){
            size_t i=(r.y+y)*source.w+r.x+x;
            auto dst=result.pix.data()+4*i;
            auto src=patch.pix.data()+4*(y*r.w+x);
            check(!mask[i]||!memcmp(dst,src,4),"conflicting overlapping translations");
            memcpy(dst,src,4);mask[i]=1;
        }
    }
    void verify()const{
        for(size_t i=0;i<mask.size();++i)if(!mask[i])
            check(!memcmp(source.pix.data()+4*i,result.pix.data()+4*i,4),"outside difference");
    }
};
inline bool match(Bank& bank,const string& member,Frame f,Composition& c,Output& out){
    const auto r=f.rect;
    string id=slot(f.id,f.seq),full=member+"#"+id;
    auto layout=at(bank.bindings,"slots").Find(member);
    bool expected=layout && layout->Find(id);
    if(!expected && !bank.shapes.contains({r.w,r.h}) && !bank.regions.contains(full) && f.id)return false;
    Image cur=c.source.crop(r);string key=cur.key();
    const auto& exact=at(bank.recipes,"exact_bank");
    const Json* entry=exact.Find(key);
    string action="exact";
    if(!entry && bank.aliases.contains(full)){
        auto& a=*bank.aliases.at(full);
        if(at(a,"w").numVal==r.w && at(a,"h").numVal==r.h){
            if(field(a,"key")==key)action="approved";
            else if(paletteMatch(cur,a))action="palette";
            if(action!="exact")entry=&at(exact,field(a,"ref"));
        }
    }
    bool hit=false;
    if(bank.regions.contains(full)){
        // Both the independent anchor and every source pixel to be covered must
        // match. Preserve any artwork, dates or event badges outside that box.
        for(auto a:bank.regions.at(full)){
            const Json& pr=*bank.parts.at(field(*a,"name"));
            auto& size=at(pr,"frame_size").arrVal;
            if(size.at(0).numVal!=r.w||size.at(1).numVal!=r.h)continue;
            Rect anchor=rect(at(pr,"anchor_rect")),paste=rect(at(pr,"paste_rect"));
            if(cur.crop(anchor).key()!=field(*a,"anchor")||cur.crop(paste).key()!=field(*a,"source"))continue;
            // The exact reviewed frame can have superior artwork to the fallback.
            // Retain it and still report that a dynamic badge needs review.
            if(entry){
                if(field(*a,"review")=="partial_badge_ja"){action="exact_partial";++out.partial;}
                break;
            }
            check(!hit,"ambiguous region");
            c.put(paste.in(r),bank.load(field(pr,"png")));
            hit=true;action="region";++out.partial;
        }
    }
    if(!hit && entry){
        const auto& ko=bank.load(field(*entry,"png"));
        if(cur.pix==ko.pix)return false; // untranslated identity assets, e.g. arrow
        c.put(r,ko);hit=true;
    }
    if(hit)++out.hits;
    else {
        auto tag=at(bank.bindings,"review").Find(key);
        if(!expected && !tag && member!="Banner.atx" && member!="LockedBanner.atx")return false;
        action=tag?tag->strVal:"review_changed";++out.pending;
    }
    out.decisions.push_back("["+QuoteJsonString(member)+","+to_string(f.id)+","+to_string(f.seq)+","+
        QuoteJsonString(action)+","+QuoteJsonString(key)+","+to_string(r.x)+","+to_string(r.y)+","+to_string(r.w)+","+to_string(r.h)+"]");
    return hit;
}
} // namespace akr
