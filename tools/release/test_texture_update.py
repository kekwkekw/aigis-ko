"""Offline update regressions. No game binary, network, or live install is used."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import lz4.frame
from PIL import Image
import assets
import auto_rebase as ar


def make_source(im, tid, name, xy=(0,0), size=None):
    # Small, independent ALAR v3 / ALTX fixture with a single movable UI frame.
    x, y = xy
    texture=Image.new("RGBA", size or (im.width+x,im.height+y))
    texture.paste(im,(x,y))
    data=bytearray(64)
    struct.pack_into("<4sBBHIH",data,0,b"ALTX",0,0,1,32,16)
    struct.pack_into("<IHHHHHH",data,16,tid,1,0,x,y,*im.size)
    struct.pack_into("<4s4x4s4xII4xI",data,32,b"ALIG",b"RGBA",*texture.size,32)
    data.extend(texture.tobytes())
    hdr=bytearray(96)
    struct.pack_into("<4sBBH",hdr,0,b"ALAR",3,0,1)
    struct.pack_into("<HHII",hdr,20,0,0,96,len(data))
    hdr[38:38+len(name)]=name.encode()
    return bytes(hdr+data)


def run(exe,game,scratch):
    reference=game/"TT/rebase_bank"
    rules=json.loads((reference/"recipes.json").read_bytes())
    bind=json.loads((assets.TT/"bindings.json").read_bytes())
    alias=next(a for a in bind["aliases"] if a["member"]=="Login.atx")
    watch=next(a for a in rules["watch_atlases"] if a["member_path"]==["Login.atx"])
    im,frames=ar.extract_atx(game/".cache"/watch["cache_key"],["Login.atx"],{})
    x,y,w,h=next(f["rect"] for f in frames if f["texture_id"]==alias["tid"])
    jp=im.crop((x,y,x+w,y+h))
    if ar.sha_im(jp)!=alias["key"]:
        raise ValueError("Fixture needs the original reviewed Login source")
    entry=rules["exact_bank"][alias["ref"]]
    ko=Image.open(reference/entry["png"]).convert("RGBA")
    tid=alias["tid"]
    count=0
    def ok(cond,label):
        nonlocal count
        if not cond:raise AssertionError(label)
        count+=1
        print("PASS",label,flush=True)
    with tempfile.TemporaryDirectory(dir=scratch) as work:
        root=Path(work).resolve()
        bank=root/"TT/rebase_bank"
        (bank/"frames").mkdir(parents=True)
        (root/"TT/inject").mkdir()
        (root/".cache").mkdir()
        p=root/".cache"/("1"*64)
        img=bank/entry["png"]
        shutil.copyfile(reference/entry["png"],img)
        rules=dict(exact_bank={alias["ref"]:entry},partial_rules=[],watch_atlases=[dict(cache_key=p.name)])
        binding=dict(schema=1,slots=bind["slots"],review={},aliases=[alias],regions=[])
        def save():
            (bank/"bindings.json").write_bytes(assets.encode(binding))
            (bank/"recipes.json").write_bytes(assets.encode(rules))
        def call(code):
            r=subprocess.run([exe,"--once"],cwd=root,capture_output=True,timeout=45)
            if r.returncode!=code:raise AssertionError((r.returncode,r.stdout,r.stderr))
            return json.loads((root/"TT/texture_update.json").read_bytes())
        def overlay():
            _,digest,_,_= (bank/"live.map").read_text().splitlines()[1].split()
            return bank/"objects"/(digest+".bin")
        def put(src,offset=(0,0),i=tid):
            p.write_bytes(make_source(src,i,"Login.atx",offset))
        put(jp,(5,3))
        save()
        a=call(0)
        result=Image.new("RGBA",(w+5,h+3));result.paste(ko,(5,3))
        ok(a["matched"]==1 and a["gpu_outputs"]==2 and
           any((bank/"objects"/(v[1]+".bin")).read_bytes()==ar.encode_dx10_bgra8(result)
               for v in a["files"][0]["result"]["images"]), "relocation, padding and outside pixels")
        ok(call(0)["cached"]==1,"unchanged source cache")
        o=overlay()
        data=o.read_bytes()
        o.write_bytes(b"bad")
        ok(call(0)["written"]==1 and o.read_bytes()==data, "truncated overlay repair")
        o.write_bytes(data[:-1]+bytes([data[-1]^1]))
        ok(call(0)["written"]==1 and o.read_bytes()==data, "same-size output corruption")
        primary=a["files"][0]["result"]["images"][0]
        installed=root/"TT/inject"/(primary[0]+".dds")
        installed.write_bytes((bank/"objects"/(primary[1]+".bin")).read_bytes())
        ok(call(0)["overlays"]==1,"prefer approved existing DDS")
        installed.write_bytes(b"DDS")
        ok(call(0)["overlays"]==2,"damaged installed DDS superseded")
        binding["aliases"]=[]
        save()
        ok(call(3)["review"]==1 and call(3)["status"]=="PARTIAL","unmatched stays pending")
        binding["aliases"]=[alias]
        save()
        ok(call(0)["matched"]==1,"rule-only change recovers without touching source")
        gen=call(0)["generation"]
        img.write_bytes(img.read_bytes()+b"\0")
        ok(call(0)["generation"]!=gen,"PNG-only change invalidates cache")
        jp2=jp.copy()
        jp2.putpixel((w//2,h//2),(0,255,0,255))
        put(jp2)
        ok(call(3)["matched"]==0,"single changed pixel rejected")
        put(jp,i=tid+1234)
        ok(call(3)["matched"]==0,
           "same image with unauthorized binding")
        pal=jp.copy()
        values=[(r^1,g,b,a) if a else (r,g,b,a) for r,g,b,a in (jp.get_flattened_data() if hasattr(jp, "get_flattened_data") else jp.getdata())]
        pal.putdata(values)
        put(pal)
        ok(call(0)["files"][0]["result"]["slots"][0][3]=="palette","strict palette remap")
        good=(bank/"live.map").read_bytes()
        p.write_bytes(p.read_bytes()[:60])
        ok(call(1)["status"]=="RETRY" and good==(bank/"live.map").read_bytes(),"incomplete download retains prior map")
        put(jp)
        plain=p.read_bytes()
        p.write_bytes(b"ALL4"+bytes(8)+lz4.frame.compress(plain,content_checksum=True))
        ok(call(0)["matched"]==1,"compressed archive")
        other=root/("2"*64)
        p.rename(other)
        ok(call(4)["matched"]==1,"rediscovery under new root path, old file waiting")
        other.rename(p)
        ok(call(0)["missing"]==0,"missing file restored")
        status=root/"TT/texture_update.json"
        def watch():
            owner=subprocess.Popen([sys.executable,"-c","import sys;sys.stdin.read(1)"],
                                   stdin=subprocess.PIPE)
            process=subprocess.Popen([exe,"--watch",str(owner.pid)],cwd=root,stdout=subprocess.DEVNULL)
            return owner,process
        def stop(pair):
            owner,process=pair
            owner.stdin.close()
            owner.wait(timeout=5)
            start=time.monotonic()
            process.wait(timeout=5)
            print("natural exit after parent (s)",round(time.monotonic()-start,3))
        def until(predicate):
            for _ in range(150):
                time.sleep(.1)
                try:state=json.loads(status.read_bytes())
                except PermissionError:continue
                if predicate(state):return state
            raise AssertionError(str(state)[:500])
        def newer(previous):
            return until(lambda state: status.stat().st_mtime_ns>previous and "matched" in state)
        # Watch must reuse verified bytes across process boundaries on local
        # NTFS. Metadata-ineligible disks retain the full verification path.
        before=status.stat().st_mtime_ns
        first=watch()
        second=None
        try:
            state=newer(before)
            can_reuse=(bank/"local.fingerprints").exists()
            ok(not can_reuse or state["files_hashed"]==0,"warm startup without source, PNG or DDS rereads")
            put(jp2)
            for expected in (0,1):
                if expected:put(jp)
                state=until(lambda s:s.get("matched")==expected)
                ok(state["files_hashed"]<=1,"same-session download "+str(expected))
            # On a truncated new download, retain last good mapping. Do not
            # evict unaffected source/PNG/output checks from the retry.
            backup=(bank/"live.map").read_bytes()
            raw=p.read_bytes()
            p.write_bytes(raw[:60])
            until(lambda s:s.get("status")=="RETRY")
            ok(backup==(bank/"live.map").read_bytes(),"watch retains mapping during partial download")
            p.write_bytes(raw)
            state=until(lambda s:s.get("matched")==1)
            ok(state["files_hashed"]<=1,"retry reuses stable fingerprints")
            # The old worker gave up after 30 x 500 ms.
            second=watch()
            time.sleep(16.5)
            ok(second[1].poll() is None,"contended watcher outlives legacy lock timeout")
            before=status.stat().st_mtime_ns
            stop(first)
            first=None
            ok(newer(before)["matched"]==1,"successor publishes after parent exits")
            # A writer can preserve mtime; NTFS change time must still invalidate.
            original=p.stat()
            put(jp2)
            os.utime(p,ns=(original.st_atime_ns,original.st_mtime_ns))
            if can_reuse:
                state=until(lambda s:s.get("matched")==0)
                ok(state["review"]==1,"same-size restored-mtime source change in watch")
        finally:
            if first:stop(first)
            if second:stop(second)
        original=p.stat()
        put(jp)
        os.utime(p,ns=(original.st_atime_ns,original.st_mtime_ns))
        before=status.stat().st_mtime_ns
        third=watch()
        try:
            ok(newer(before)["matched"]==1,"restored-mtime source edit across restart")
        finally:stop(third)

        # Wait for the first immutable object of a multi-atlas update before
        # closing the owner. This exercises active decoding, not an idle wait.
        oldmap=(bank/"live.map").read_bytes()
        oldcount=json.loads(status.read_bytes())["overlays"]
        oldobjects=set((bank/"objects").glob("*.bin"))
        for i in range(6):
            (root/".cache"/f"{i+20:064x}").write_bytes(
                make_source(jp,tid,"Login.atx",(5+i,5),size=(2048,2048)))
        fourth=watch()
        try:
            for _ in range(1000):
                if set((bank/"objects").glob("*.bin"))-oldobjects:break
                time.sleep(.01)
            else:raise AssertionError("new atlas objects not observed")
        finally:stop(fourth)
        ok((bank/"live.map").read_bytes()==oldmap,"mid-rebuild parent exit keeps previous live map")
        before=status.stat().st_mtime_ns
        fifth=watch()
        try:
            state=newer(before)
            ok(state["matched"]==7 and state["overlays"]==oldcount+6,"next worker completes interrupted update")
        finally:stop(fifth)
    print("Passed", count)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    for name in ("exe","game","scratch"):parser.add_argument(name,type=Path)
    args=parser.parse_args()
    run(args.exe.resolve(),args.game.resolve(),args.scratch.resolve())
