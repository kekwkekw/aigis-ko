#pragma once
#include "matcher.hpp"

namespace akr {
// Metadata is a lookup hint only. Keep the full source SHA as the index key.
// Require NTFS change time (not just length/mtime) and the actual file identity
// so replacement, a timestamp-preserving copy, and same-sized edits invalidate it.
struct Stamp {
    uint64_t size,created,written,changed,id;
    DWORD volume;
    bool operator==(const Stamp&) const = default;
    string key(const string& path) const {
        return sha(bytesOf(path+"|"+to_string(volume)+"|"+to_string(id)+"|"+
            to_string(size)+"|"+to_string(created)+"|"+to_string(written)+"|"+to_string(changed)));
    }
};
using Stamps=map<string,Stamp>;
inline DWORD ntfsVolume(){
    wchar_t root[MAX_PATH]{},name[32]{};
    DWORD serial=0;
    if(GetVolumePathNameW(fs::current_path().c_str(),root,MAX_PATH) &&
       GetDriveTypeW(root)==DRIVE_FIXED &&
       GetVolumeInformationW(root,nullptr,0,&serial,nullptr,nullptr,name,32) &&
       !_wcsicmp(name,L"NTFS"))return serial;
    return 0;
}
inline Stamp stamp(const fs::path& path){
    cancelPoint();
    HANDLE h=CreateFileW(path.c_str(),FILE_READ_ATTRIBUTES,
        FILE_SHARE_READ|FILE_SHARE_WRITE|FILE_SHARE_DELETE,nullptr,OPEN_EXISTING,0,nullptr);
    check(h!=INVALID_HANDLE_VALUE,"cannot stat "+path.filename().string());
    BY_HANDLE_FILE_INFORMATION info{};
    FILE_BASIC_INFO basic{};
    bool ok=GetFileInformationByHandle(h,&info);
    if(!GetFileInformationByHandleEx(h,FileBasicInfo,&basic,sizeof basic))basic.ChangeTime.QuadPart=0;
    CloseHandle(h);
    check(ok,"missing file identity");
    auto number=[](DWORD hi,DWORD lo){return (uint64_t(hi)<<32)|lo;};
    auto ticks=[&](FILETIME t){return number(t.dwHighDateTime,t.dwLowDateTime);};
    return {number(info.nFileSizeHigh,info.nFileSizeLow),ticks(info.ftCreationTime),
        ticks(info.ftLastWriteTime),uint64_t(basic.ChangeTime.QuadPart),
        number(info.nFileIndexHigh,info.nFileIndexLow),info.dwVolumeSerialNumber};
}

struct Fingerprints {
    // The local file accelerates restarts. --once and --rebuild always audit
    // actual bytes, then prime a future --watch run with the verified results.
    fs::path file="TT/rebase_bank/local.fingerprints";
    DWORD volume=ntfsVolume();
    map<string,string> saved;
    map<string,pair<Stamp,string>> seen;
    unsigned reused=0,readFiles=0;
    uint64_t readBytes=0;
    bool cacheable(const Stamp& s)const{
        return volume && s.volume==volume && s.changed && s.id;
    }
    explicit Fingerprints(bool restore){
        if(!restore || !volume || !fs::exists(file))return;
        try{
            auto bytes=read(file);
            if(bytes.size()<64 || (bytes.size()-64)%128)return;
            string_view data((char*)bytes.data(),bytes.size());
            if(data.substr(0,64)!=sha(bytesOf(data.substr(64)),"AKR-local-v1"))return;
            for(size_t i=64;i<data.size();i+=128){
                if(!hexId(data.substr(i,64),64)||!hexId(data.substr(i+64,64),64)){
                    saved.clear();return;
                }
                saved.emplace(data.substr(i,64),data.substr(i+64,64));
            }
        }catch(const exception&){saved.clear();}
    }
    string lookup(const string& path,const Stamp& s){
        cancelPoint();
        auto it=seen.find(path);
        if(it!=seen.end() && it->second.first==s){
            ++reused;return it->second.second;
        }
        if(!saved.empty() && cacheable(s)){
            auto entry=saved.find(s.key(path));
            if(entry!=saved.end()){
                seen[path]={s,entry->second};++reused;return entry->second;
            }
        }
        return {};
    }
    void remember(const string& path,const Stamp& s,const string& value){
        seen[path]={s,value};++readFiles;readBytes+=s.size;
    }
    string digest(const fs::path& file,const Stamps& now){
        auto path=file.generic_string();
        const auto& s=now.at(path);
        string value=lookup(path,s);
        if(value.empty()){
            value=sha(read(file));
            remember(path,s,value);
        }
        return value;
    }
    string encode(const Stamps& now){
        string body;
        for(auto& [p,s]:now){
            auto it=seen.find(p);
            if(it!=seen.end() && it->second.first==s && cacheable(s))body+=s.key(p)+it->second.second;
        }
        return sha(bytesOf(body),"AKR-local-v1")+body;
    }
};
} // namespace akr
