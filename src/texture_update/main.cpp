#include "fingerprints.hpp"
#include <iostream>
namespace akr {
constexpr string_view version=AIGISKR_VERSION_STR;
string text(Slice b){return string((const char*)b.data(),b.size());}
void atomicWrite(fs::path p,Slice b){
    cancelPoint();
    fs::create_directories(p.parent_path());
    auto tmp=p;tmp+=L".staging";
    {ofstream f(tmp,ios::binary|ios::trunc);f.write((const char*)b.data(),b.size());f.close();check(bool(f),"write failed");}
    check(sha(read(tmp))==sha(b),"verify failed");
    for(int n=0;n<6;++n){
        cancelPoint();
        if(MoveFileExW(tmp.c_str(),p.c_str(),MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH))return;
        Sleep(50);
    }
    throw runtime_error("commit failed");
}
void atomicWrite(fs::path p,const string& s){atomicWrite(p,bytesOf(s));}
bool correct(fs::path p,const string& digest){
    try{return fs::is_regular_file(p)&&sha(read(p))==digest;}catch(const exception&){return false;}
}
Stamps snapshot(){
    Stamps entries;
    for(string dir:{"",".cache/","TT/rebase_bank/frames/","TT/rebase_bank/","TT/inject/","TT/rebase_bank/objects/"}){
        if(!dir.empty()&&!fs::exists(dir))continue;
        for(auto& f:fs::directory_iterator(dir.empty()?".":dir)){
            auto s=f.path().filename().u8string();
            string name((const char*)s.data(),s.size());
            if(dir=="TT/rebase_bank/"){
                if(name!="bindings.json"&&name!="recipes.json")continue;
            }else if(!dir.starts_with("TT/")){
                if(!hexId(name,64))continue;
            }else if(!(name.ends_with(".dds")||name.ends_with(".bin")||name.ends_with(".png")))continue;
            if(f.is_regular_file())entries[dir+name]=stamp(f.path());
        }
    }
    return entries;
}
struct Run {
    fs::path tt="TT",root=tt/"rebase_bank",objects=root/"objects";
    Bank& bank;
    Fingerprints& cache;
    const Stamps& now;
    map<string,string>& index;
    map<string,Stamp> repaired;
    Run(Bank& rules,Fingerprints& state,const Stamps& observed,map<string,string>& memo)
        :bank(rules),cache(state),now(observed),index(memo){}
    bool verified(const fs::path& file,const string& digest){
        const auto key=file.generic_string();
        if(repaired.contains(key))return true; // content-addressed .bin just written and verified
        return now.contains(key) && cache.digest(file,now)==digest;
    }
    map<string,string> active,outputs;
    vector<string> waiting,results;
    unsigned cacheHits=0,hits=0,pending=0,regions=0,scanned=0,repairs=0;
    string empty;
    bool force=false;
    void synthesize(Slice data,const string& member,Output& out){
        cancelPoint();
        Image im=decode(data);
        auto list=frames(data,im.w,im.h);
        Composition canvas(im);
        bool matched=false;
        for(auto f:list){
            cancelPoint();
            if(match(bank,member,f,canvas,out))matched=true;
        }
        if(!matched)return;
        canvas.verify();
        for(unsigned pass=0;pass<2;++pass){
            cancelPoint();
            unsigned w=pass?bit_ceil(im.w):im.w,h=pass?bit_ceil(im.h):im.h;
            if(pass && im.w==w && im.h==h)break;
            check(w*h<=16777216,"padded atlas");
            auto key=gpuHash(im.bgra(w,h));
            auto blob=dds(canvas.result,w,h);
            auto digest=sha(blob);
            fs::path obj=objects/(digest+".bin");
            fs::path base=tt/"inject"/(key+".dds");
            // Preserve valid pre-existing DDS with equivalent pixels but alternate header flags.
            if(fs::exists(base)){
                auto old=read(base);
                const string oldDigest=sha(old);
                if(now.contains(base.generic_string()))
                    cache.remember(base.generic_string(),now.at(base.generic_string()),oldDigest);
                if(old.size()==blob.size() && sig(old,"DDS ") && u32(old,4)==124 &&
                   u32(old,12)==h && u32(old,16)==w && u32(old,76)==32 &&
                   u32(old,84)==u32(blob,84) && u32(old,128)==87 && u32(old,132)==3 &&
                   u32(old,140)==1 && !memcmp(old.data()+148,blob.data()+148,old.size()-148))
                    digest=oldDigest;
            }
            if(!verified(base,digest) && !verified(obj,digest)){
                atomicWrite(obj,blob);++repairs;
                repaired[obj.generic_string()]=stamp(obj);
                cache.seen[obj.generic_string()]={repaired.at(obj.generic_string()),digest};
            }
            out.images.push_back("[\""+key+"\",\""+digest+"\","+to_string(w)+","+to_string(h)+"]");
        }
    }
    bool resolve(const Json& record){
        for(auto& row:at(record,"images").arrVal){
            const auto& a=row.arrVal;
            const string& key=a.at(0).strVal;const string& digest=a.at(1).strVal;
            check(hexId(key,16)&&hexId(digest,64),"bad cache mapping");
            if(auto it=outputs.find(key);it!=outputs.end()){
                check(it->second==digest,"conflicting GPU outputs "+key);continue;
            }
            if(!verified(tt/"inject"/(key+".dds"),digest)){
                if(!verified(objects/(digest+".bin"),digest))return false;
                active[key]=digest+" "+to_string(unsigned(a.at(2).numVal))+" "+to_string(unsigned(a.at(3).numVal));
            }
            outputs[key]=digest;
        }
        return true;
    }
    string indexText;
    set<string> emitted;
    void openIndex(const fs::path& path){
        if(force || !fs::exists(path))return;
        auto data=read(path);
        if(data.size()<=64 || sha(Slice(data).subspan(64),bank.generation)!=text(sub(data,0,64)))return;
        istringstream in(text(Slice(data).subspan(64)));string line;
        while(getline(in,line))if(line.size()>64)index[line.substr(0,64)]=line.substr(64);
    }
    void process(const string& path,const string& digest,const Bytes& bytes){
        string body;
        Json row;
        if(!force && index.contains(digest)){
            row=parse(bytesOf(index.at(digest)));
            if(resolve(row)){body=index.at(digest);++cacheHits;}
        }
        if(body.empty()){
            Output out;
            auto visit=[&](const string& name,Slice b){synthesize(b,name,out);};
            if(bytes.empty()){
                auto fresh=read(path);check(sha(fresh)==digest,"source changed before repair");
                walk(fresh,"",visit);
            }else walk(bytes,"",visit);
            body=out.json();row=parse(bytesOf(body));
            check(resolve(row),"missing verified object");
            index[digest]=body;
        }
        if(emitted.insert(digest).second)indexText+=digest+body+"\n";
        ++scanned;
        unsigned n=unsigned(at(row,"hits").numVal),p=unsigned(at(row,"review").numVal),q=unsigned(at(row,"partial").numVal);
        if(!n && !p && !bank.watched.contains(path))return;
        hits+=n;pending+=p;regions+=q;
        const string state=!n?"REVIEW":(q||p?"PARTIAL":"APPLIED");
        if(!n && !p)++pending;
        results.push_back("{\"path\":"+QuoteJsonString(path)+",\"source\":\""+digest+"\",\"status\":\""+state+"\",\"result\":"+body+"}");
    }
    int execute(const Stamps& before,ULONGLONG start,bool loadIndex){
        if(loadIndex){
            openIndex(root/"seed.index");
            openIndex(root/"runtime.index");
        }
        for(auto& path:bank.watched)if(!before.contains(path))waiting.push_back(QuoteJsonString(path));
        // Prioritize watched sources. Also inspect new resource names and moved archives.
        const string ignored(64,'0'); // unrecognized, unwatched container
        for(bool watched:{true,false})for(auto& [p,stamp]:before){
            if(p.starts_with("TT/")||bank.watched.contains(p)!=watched)continue;
            try{
                check(stamp.size>=4,"empty or incomplete source");
                auto digest=cache.lookup(p,stamp);
                if(!digest.empty() && (!watched || digest!=ignored)){
                    if(digest!=ignored)process(p,digest,{});
                    continue;
                }
                auto raw=read(p);
                if(!watched && !sig(raw,"ALAR")&&!sig(raw,"ALL4")&&!sig(raw,"ALTX")){
                    cache.remember(p,stamp,ignored);continue;
                }
                if(watched)check(sig(raw,"ALAR")||sig(raw,"ALL4")||sig(raw,"ALTX"),"unrecognized source");
                digest=sha(raw);
                cache.remember(p,stamp,digest);
                process(p,digest,raw);
            }catch(const exception& e){throw runtime_error(p+" "+e.what());}
        }
        auto expected=before;
        for(auto& [p,s]:repaired)expected[p]=s;
        auto after=snapshot();
        if(expected!=after){
            auto it=mismatch(expected.begin(),expected.end(),after.begin(),after.end());
            throw runtime_error("source changed during processing: "+
                (it.first==expected.end()?it.second->first:it.second==after.end()?it.first->first:
                 min(it.first->first,it.second->first)));
        }
        cancelPoint();
        string mapText="AKR2\n";
        for(auto& [k,v]:active)mapText+=k+" "+v+"\n";
        const string status=!waiting.empty()?"WAITING":pending||regions?"PARTIAL":"APPLIED";
        string summary="\"version\":\""+string(version)+"\",\"status\":\""+status+"\",\"generation\":\""+bank.generation+
            "\",\"examined\":"+to_string(scanned)+",\"cached\":"+to_string(cacheHits)+",\"matched\":"+to_string(hits)+
            ",\"regions\":"+to_string(regions)+",\"review\":"+to_string(pending)+",\"missing\":"+to_string(waiting.size())+
            ",\"gpu_outputs\":"+to_string(outputs.size())+",\"overlays\":"+to_string(active.size())+
            ",\"written\":"+to_string(repairs)+",\"elapsed_ms\":"+to_string(GetTickCount64()-start)+
            ",\"fingerprint_hits\":"+to_string(cache.reused)+",\"files_hashed\":"+to_string(cache.readFiles)+
            ",\"hash_input_bytes\":"+to_string(cache.readBytes);
        // Publish immutable content before switching the sole renderer-facing pointer.
        auto report="{"+summary+",\"index_sha256\":\""+sha(bytesOf(mapText))+"\",\"waiting\":"+jsonArray(waiting)+
            ",\"files\":"+jsonArray(results)+"}\n";
        string merged=sha(bytesOf(indexText),bank.generation)+indexText;
        if(!correct(root/"runtime.index",sha(bytesOf(merged))))atomicWrite(root/"runtime.index",merged);
        if(cache.volume){
            auto hints=cache.encode(after);
            if(!correct(cache.file,sha(bytesOf(hints))))atomicWrite(cache.file,hints);
        }
        cancelPoint();
        if(repairs || !correct(root/"live.map",sha(bytesOf(mapText))))atomicWrite(root/"live.map",mapText);
        atomicWrite(tt/"texture_update.json",report);
        cout<<"{"<<summary<<"}"<<endl;
        return !waiting.empty()?4:pending||regions?3:0;
    }
};
// Avoid opening thousands of files every few seconds in an idle game.
// Periodic reconciliation also catches missing/replaced directories.
struct Changes {
    vector<HANDLE> waits;
    explicit Changes(HANDLE parent){
        if(!parent)return;
        waits.push_back(parent);
        for(auto dir:{L".",L".cache",L"TT/inject",L"TT/rebase_bank"}){
            auto h=FindFirstChangeNotificationW(dir,wstring_view(dir)==L"TT/rebase_bank",
                FILE_NOTIFY_CHANGE_FILE_NAME|FILE_NOTIFY_CHANGE_LAST_WRITE|FILE_NOTIFY_CHANGE_SIZE);
            if(h!=INVALID_HANDLE_VALUE)waits.push_back(h);
        }
    }
    ~Changes(){
        for(size_t i=1;i<waits.size();++i)FindCloseChangeNotification(waits[i]);
    }
    bool wait(unsigned delay){
        if(waits.empty())return false;
        if(delay)return WaitForSingleObject(waits.front(),delay)==WAIT_TIMEOUT;
        DWORD result=WaitForMultipleObjects(DWORD(waits.size()),waits.data(),FALSE,waits.size()==5?30000:3000);
        if(result==WAIT_OBJECT_0)return false;
        if(result==WAIT_TIMEOUT)return true;
        if(result==WAIT_FAILED)return WaitForSingleObject(waits.front(),3000)==WAIT_TIMEOUT;
        auto n=result-WAIT_OBJECT_0;
        if(!FindNextChangeNotification(waits.at(n))){
            FindCloseChangeNotification(waits[n]);
            waits.erase(waits.begin()+n);
        }
        return WaitForSingleObject(waits.front(),650)==WAIT_TIMEOUT;
    }
};
int run(bool force,HANDLE parent){
    Changes changes(parent);
    Stamps previous,bankStamps;
    Fingerprints cache(parent!=nullptr);
    map<string,string> memo;
    unique_ptr<Bank> bank;
    auto rules=[](const Stamps& state){
        Stamps result;
        for(auto& [path,t]:state)if(path.starts_with("TT/rebase_bank/")&&!path.ends_with(".bin"))result.emplace(path,t);
        return result;
    };
    bool retry=true;
    unsigned delay=0;
    int code=1;
    do{
        try {
            auto start=GetTickCount64();
            cache.reused=cache.readFiles=0;cache.readBytes=0;
            auto current=snapshot();
            if(retry || current!=previous){
                auto selected=rules(current);
                bool loadIndex=!bank || bankStamps!=selected;
                if(loadIndex){
                    auto digest=[&](const fs::path& p){return cache.digest(p,current);};
                    bank=make_unique<Bank>("TT/rebase_bank",digest);
                    bankStamps=std::move(selected);
                    memo.clear();
                }
                // Keep verified hashes and successful compositions across retries.
                // Only a rules change invalidates the composition index.
                Run job(*bank,cache,current,memo);job.force=force;
                code=job.execute(current,start,loadIndex);
                for(auto& [p,s]:job.repaired)current[p]=s;
                previous=std::move(current);delay=0;retry=false;
            }
        }catch(const exception& e){
            code=1;retry=true;delay=delay?min(15000u,delay*2):800;
            cerr<<e.what()<<endl;
            try{atomicWrite("TT/texture_update.json","{\"status\":\"RETRY\",\"last_mapping_retained\":true,\"reason\":"+QuoteJsonString(e.what())+"}\n");}catch(const exception&){}
        }
    }while(changes.wait(delay));
    return code;
}
}
int wmain(int argc,wchar_t** argv){
    using namespace akr;
    HANDLE parent=nullptr;
    bool force=false;
    if(argc==3 && wstring_view(argv[1])==L"--watch"){
        parent=OpenProcess(SYNCHRONIZE,FALSE,wcstoul(argv[2],nullptr,10));if(!parent)return 2;
    }else if(argc==2 && wstring_view(argv[1])==L"--rebuild")force=true;
    else if(argc!=2 || wstring_view(argv[1])!=L"--once")return 2;
    if(!fs::exists("TT/rebase_bank/recipes.json"))return 2;
    HANDLE lock=CreateFileW(L"TT\\rebase_bank\\worker.lock",GENERIC_WRITE,0,nullptr,OPEN_ALWAYS,FILE_ATTRIBUTE_NORMAL,nullptr);
    // An older worker may be in a long rebase. Stay queued for this game's
    // lifetime, and only retry actual lock contention (never permission errors).
    while(lock==INVALID_HANDLE_VALUE && parent && GetLastError()==ERROR_SHARING_VIOLATION){
        if(WaitForSingleObject(parent,250)!=WAIT_TIMEOUT)return 0;
        lock=CreateFileW(L"TT\\rebase_bank\\worker.lock",GENERIC_WRITE,0,nullptr,OPEN_ALWAYS,FILE_ATTRIBUTE_NORMAL,nullptr);
    }
    if(lock==INVALID_HANDLE_VALUE)return 5;
    if(FAILED(CoInitializeEx(nullptr,COINIT_MULTITHREADED)))return 2;
    parentProcess=parent;
    int rc=0;
    try{rc=run(force,parent);}catch(const Stopped&){}
    CloseHandle(lock);if(parent)CloseHandle(parent);return rc;
}
