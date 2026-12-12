#pragma once
// Read-only, bounded decoders for the client's atlas containers. All pixels are RGBA.
#include <windows.h>
#include <bcrypt.h>
#include <wincodec.h>
#include <wrl/client.h>
#include <algorithm>
#include <array>
#include <bit>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <map>
#include <set>
#include <span>
#include <stdexcept>
#include <string>
#include <vector>
#include "core/mini_json.hpp"

namespace akr {
using namespace std;
namespace fs = std::filesystem;
using Bytes = vector<uint8_t>;
using Slice = span<const uint8_t>;
using Json = aigiskr::core::JsonValue;
using aigiskr::core::QuoteJsonString;
using Microsoft::WRL::ComPtr;
// Only the watch process has a parent. Keep cancellation distinct from a
// malformed download: never emit RETRY or replace a live map on shutdown.
struct Stopped {};
inline HANDLE parentProcess = nullptr;
inline void cancelPoint() {
    if(parentProcess && WaitForSingleObject(parentProcess,0)!=WAIT_TIMEOUT)throw Stopped{};
}
inline void check(bool ok, const string& msg) { if (!ok) throw runtime_error(msg); }
inline const Json& at(const Json& j, string_view name) {
    auto p = j.Find(name); check(p != nullptr,"missing "+string(name)); return *p;
}
inline Slice sub(Slice b, size_t i, size_t n) {
    check(i<=b.size() && n<=b.size()-i, "truncated data"); return b.subspan(i,n);
}
inline uint32_t u32(Slice b,size_t i) { uint32_t v; memcpy(&v,sub(b,i,4).data(),4);return v; }
inline uint16_t u16(Slice b,size_t i) { uint16_t v; memcpy(&v,sub(b,i,2).data(),2);return v; }
inline bool sig(Slice b,const char* s) { return b.size()>=4 && !memcmp(b.data(),s,4); }
inline Bytes read(const fs::path& p) {
    cancelPoint();
    ifstream f(p,ios::binary|ios::ate);
    const auto size=f.tellg();
    check(size>=0 && size<=256*1024*1024,"cannot read "+p.filename().string());
    Bytes b(size_t(size),0);
    f.seekg(0);
    for(size_t off=0;off<b.size();){
        cancelPoint();
        size_t n=min<size_t>(256*1024,b.size()-off);
        check(bool(f.read((char*)b.data()+off,n)), "short read");
        off+=n;
    }
    return b;
}
inline string sha(Slice bytes, string_view prefix={}) {
    static BCRYPT_ALG_HANDLE alg=[]{
        BCRYPT_ALG_HANDLE a{};
        check(BCryptOpenAlgorithmProvider(&a,BCRYPT_SHA256_ALGORITHM,nullptr,0)==0,"sha256 provider");
        return a;
    }();
    BCRYPT_HASH_HANDLE h{};
    check(BCryptCreateHash(alg,&h,nullptr,0,nullptr,0,0)==0,"sha256 init");
    uint8_t digest[32];
    bool ok=(prefix.empty() || BCryptHashData(h,(PUCHAR)prefix.data(),ULONG(prefix.size()),0)==0) &&
        BCryptHashData(h,(PUCHAR)bytes.data(),ULONG(bytes.size()),0)==0 &&
        BCryptFinishHash(h,digest,32,0)==0;
    BCryptDestroyHash(h); check(ok,"sha256");
    string hex;hex.reserve(64);
    for (auto v:digest) {hex+="0123456789abcdef"[v>>4];hex+="0123456789abcdef"[v&15];}
    return hex;
}
inline Slice bytesOf(string_view s) { return {(const uint8_t*)s.data(),s.size()}; }
inline Json parse(Slice b) {
    Json j; string err;
    if(!aigiskr::core::ParseJson({(const char*)b.data(),b.size()},j,err)) throw runtime_error(err);
    return j;
}
inline uint32_t xxh32(Slice b) {
    constexpr uint32_t a=2654435761u,c=2246822519u,d=3266489917u,e=668265263u,f=374761393u;
    uint32_t h=f;size_t i=0;
    if(b.size()>=16){
        uint32_t v[]={a+c,c,0,0u-a};
        while(i+16<=b.size())for(auto& q:v){q=rotl(q+u32(b,i)*c,13)*a;i+=4;}
        h=rotl(v[0],1)+rotl(v[1],7)+rotl(v[2],12)+rotl(v[3],18);
    }
    h+=uint32_t(b.size());
    while(i+4<=b.size()){h=rotl(h+u32(b,i)*d,17)*e;i+=4;}
    while(i<b.size())h=rotl(h+b[i++]*f,11)*a;
    h=(h^(h>>15))*c; h=(h^(h>>13))*d;return h^(h>>16);
}
inline Bytes unpack(Slice b){
    check(b.size()>=19 && u32(b,12)==0x184D2204,"LZ4 frame");
    const auto fl=b[16]; check((fl&0xc3)==0x40,"LZ4 flags");
    size_t i=18+((fl&8)?8:0);
    check(i<b.size() && uint8_t(xxh32(sub(b,16,i-16))>>8)==b[i],"LZ4 header");
    ++i;Bytes out;
    constexpr size_t cap=128*1024*1024;
    for(;;){
        cancelPoint();
        uint32_t n=u32(b,i);i+=4;if(!n)break;
        auto block=sub(b,i,n&0x7fffffff);i+=block.size();
        if(fl&16){check(u32(b,i)==xxh32(block),"LZ4 block");i+=4;}
        check(block.size()<=4194304,"block size");
        if(n>>31){ check(block.size()<=cap-out.size(),"raw length");out.insert(out.end(),block.begin(),block.end());continue; }
        const size_t start=(fl&32)?out.size():0;
        size_t j=0;
        auto length=[&](size_t m){
            if(m==15){uint8_t v;do{check(j<block.size(),"length");v=block[j++];m+=v;}while(v==255);}
            return m;
        };
        while(j<block.size()){
            uint8_t t=block[j++];
            auto lit=length(t>>4);
            check(lit<=cap-out.size(),"literal length");
            auto s=sub(block,j,lit);out.insert(out.end(),s.begin(),s.end());j+=lit;
            if(j==block.size())break;
            size_t offset=u16(block,j);j+=2;size_t cnt=length(t&15)+4;
            check(offset && offset<=out.size()-start && cnt<=cap-out.size(),"match length");
            size_t k=out.size();out.resize(k+cnt);
            for(size_t x=k;x<k+cnt;++x)out[x]=out[x-offset];
        }
    }
    if(fl&4)check(xxh32(out)==u32(b,i),"LZ4 content");
    return out;
}
template<class Visit>
void walk(Slice b,string path,Visit& visit,int depth=0){
    cancelPoint();
    check(depth<10,"container depth");
    if(sig(b,"ALL4")){auto data=unpack(b);walk(data,path,visit,depth+1);return;}
    if(sig(b,"ALTX")){visit(path,b);return;}
    if(!sig(b,"ALAR"))return;
    unsigned count=u16(b,6),version=b[4];
    check(version==2||version==3,"ALAR version");
    size_t p=version==3?((0x12+count*2+3)&~3u):16;
    for(unsigned idx=0;idx<count;++idx){
        size_t pos=u32(b,p+4),len=u32(b,p+8);
        size_t name=version==3?p+18:pos-34,end=name;
        while(end<b.size() && b[end])++end;
        check(end<b.size() && end-name<=1024,"member name");
        string key((const char*)b.data()+name,end-name);
        p=version==3?((end+4)&~3u):p+16;
        walk(sub(b,pos,len),path.empty()?key:path+"/"+key,visit,depth+1);
    }
}
struct Rect {
    unsigned x,y,w,h;
    bool inside(unsigned width,unsigned height)const {
        return w && h && x<=width && y<=height && w<=width-x && h<=height-y;
    }
    Rect in(Rect r)const {check(inside(r.w,r.h),"region bounds");return {x+r.x,y+r.y,w,h};}
};
struct Image{
    unsigned w,h;
    Bytes pix;
    Image(unsigned width,unsigned height):w(width),h(height){
        check(w && h && w<=8192 && h<=8192 && w*h<=16777216,"image size");
        pix.resize(w*h*4);
    }
    Image crop(Rect r)const{
        check(r.inside(w,h),"crop");
        Image dst(r.w,r.h);
        for(unsigned y=0;y<r.h;++y)memcpy(dst.pix.data()+y*r.w*4,pix.data()+((r.y+y)*w+r.x)*4,r.w*4);
        return dst;
    }
    string key()const{return sha(pix,to_string(w)+"x"+to_string(h)+":");}
    Bytes bgra(unsigned width,unsigned height)const {
        Bytes b(width*height*4);
        for(unsigned y=0;y<h;++y)for(unsigned x=0;x<w;++x){
            const auto src=pix.data()+4*(y*w+x);auto dst=b.data()+4*(y*width+x);
            dst[0]=src[2];dst[1]=src[1];dst[2]=src[0];dst[3]=src[3];
        }
        return b;
    }
};
inline Image png(const Bytes& data){
    static ComPtr<IWICImagingFactory> factory;
    if(!factory)check(SUCCEEDED(CoCreateInstance(CLSID_WICImagingFactory,nullptr,CLSCTX_INPROC_SERVER,IID_PPV_ARGS(&factory))),"WIC");
    ComPtr<IWICStream> stream;
    ComPtr<IWICBitmapDecoder> dec;ComPtr<IWICBitmapFrameDecode> frame;
    ComPtr<IWICBitmapSource> rgba;UINT w,h;
    check(SUCCEEDED(factory->CreateStream(&stream)) &&
          SUCCEEDED(stream->InitializeFromMemory((BYTE*)data.data(),DWORD(data.size()))) &&
          SUCCEEDED(factory->CreateDecoderFromStream(stream.Get(),nullptr,WICDecodeMetadataCacheOnLoad,&dec)) &&
          SUCCEEDED(dec->GetFrame(0,&frame)) && SUCCEEDED(frame->GetSize(&w,&h)) &&
          SUCCEEDED(WICConvertBitmapSource(GUID_WICPixelFormat32bppRGBA,frame.Get(),&rgba)),"PNG decode");
    Image im(w,h);
    check(SUCCEEDED(rgba->CopyPixels(nullptr,w*4,UINT(im.pix.size()),im.pix.data())),"PNG pixels");
    return im;
}
inline Image decode(Slice data){
    size_t i=u32(data,8);
    auto b=sub(data,i,data.size()-i);
    check(sig(b,"ALIG"),"missing ALIG");
    Image im(u32(b,16),u32(b,20));
    size_t start=u32(b,28),n=im.w*im.h;
    auto src=sub(b,start,b.size()-start),fmt=sub(b,8,4);
    if(sig(fmt,"RGBA")) memcpy(im.pix.data(),sub(src,0,4*n).data(),4*n);
    else if(sig(fmt,"ABG4")){
        sub(src,0,n*2);
        for(size_t k=0;k<n;++k){
            unsigned q=u16(src,2*k);
            for(int c=0;c<4;++c)im.pix[k*4+c]=uint8_t(((q>>(12-4*c))&15)*17);
        }
    }else{
        unsigned bits=sig(fmt,"PAL8")?8:sig(fmt,"PAL6")?16:sig(fmt,"PAL4")?4:sig(fmt,"PAL1")?1:0;
        check(bits!=0,"palette format");
        unsigned count=u16(b,6);
        auto palette=sub(b,32,4*count);sub(src,0,(n*bits+7)/8);
        for(size_t k=0;k<n;++k){
            unsigned ix=bits==16?u16(src,k*2):((src[k*bits/8]>>(k*bits%8))&((1u<<bits)-1));
            check(ix<count,"palette index");memcpy(im.pix.data()+k*4,palette.data()+ix*4,4);
        }
    }
    return im;
}
struct Frame{unsigned id,seq;Rect rect;};
inline vector<Frame> frames(Slice b,unsigned w,unsigned h){
    vector<Frame> result;size_t pos=0;
    for(unsigned i=0,count=u16(b,6);i<count;++i){
        size_t d=u16(b,12+i*2);pos=b[4]?pos+d:d;
        unsigned id=u32(b,pos),n=u16(b,pos+4);
        if(!n)result.push_back({id,0,{0,0,w,h}});
        check(result.size()+n<100000,"frame count");
        for(unsigned j=0;j<n;++j){
            size_t p=pos+8+8*j;
            Rect r{u16(b,p),u16(b,p+2),u16(b,p+4),u16(b,p+6)};
            if(!r.w||!r.h)continue;
            check(r.inside(w,h),"frame outside image");
            result.push_back({id,j,r});
        }
    }
    return result;
}
inline string gpuHash(Slice b){
    uint64_t h=0x27D4EB2F165667C5ull;
    for(size_t i=0;i<b.size();i+=8){
        uint64_t v=0;memcpy(&v,b.data()+i,min(size_t(8),b.size()-i));
        h=rotl(h^(v*0x9E3779B185EBCA87ull),31)*0xC2B2AE3D27D4EB4Full;
    }
    h^=b.size();h=(h^(h>>33))*0xFF51AFD7ED558CCDull;
    h=(h^(h>>33))*0xC4CEB9FE1A85EC53ull;h^=h>>33;
    char buf[17];sprintf_s(buf,"%016llX",h);return buf;
}
inline Bytes dds(const Image& im,unsigned w,unsigned h){
    uint32_t header[37]={0x20534444,124,0x1007,h,w,0,1,1};
    header[19]=32;header[20]=4;header[21]=0x30315844;header[27]=0x1000;
    header[32]=87;header[33]=3;header[35]=1;
    auto data=im.bgra(w,h);data.insert(data.begin(),(uint8_t*)header,(uint8_t*)header+148);
    return data;
}
} // namespace akr
