"""Export validated native outputs to an independent release input directory."""
import argparse
from hashlib import sha256
from pathlib import Path
import json
import shutil
import assets


def export(game, dest):
    tt=game/"TT"
    bank=tt/"rebase_bank"
    report=json.loads((tt/"texture_update.json").read_bytes())
    if report["status"] not in {"APPLIED", "PARTIAL"} or report["missing"]:
        raise ValueError("Incomplete snapshot")
    manifest=json.loads((tt/"texture_manifest_r2.json").read_bytes())
    roles=manifest["roles"]
    _,dims=assets.summarize(roles)
    seed=(bank/"runtime.index").read_bytes()
    if seed[:64].decode()!=sha256(report["generation"].encode()+seed[64:]).hexdigest():
        raise ValueError("Inconsistent native index")
    dest.mkdir(parents=True, exist_ok=False)
    dst=dest/"rebase_bank"
    dst.mkdir()
    for n in ["bindings.json","recipes.json"]:
        shutil.copyfile(bank/n,dst/n)
    (dst/"seed.index").write_bytes(seed)
    recipes=json.loads((bank/"recipes.json").read_bytes())
    (dst/"frames").mkdir()
    for rule in list(recipes["exact_bank"].values())+recipes["partial_rules"]:
        for field in ("png","anchor_png"):
            if field in rule:
                name=rule[field]
                if Path(name).parent!=Path("frames") or Path(name).suffix!=".png":
                    raise ValueError(name)
                shutil.copyfile(bank/name,dst/name)
    inject=dest/"inject"
    inject.mkdir()
    for h in sorted(dims):
        shutil.copyfile(tt/"inject"/(h+".dds"),inject/(h+".dds"))
    added=set()
    for row in report["files"]:
        for h,digest,w,height in row["result"]["images"]:
            f=inject/(h+".dds")
            if f.exists():
                if sha256(f.read_bytes()).hexdigest()!=digest:
                    raise ValueError("Existing release input would change: "+h)
                continue
            raw=(bank/"objects"/(digest+".bin")).read_bytes()
            if sha256(raw).hexdigest()!=digest:
                raise ValueError(h)
            assets.verify_image(f.name,raw,{h:(w,height)},{})
            f.write_bytes(raw)
            added.add(h)
            roles.append(dict(role="frame_bank__"+h.lower(),ui_owner="Frame bank "+h,status="CONFIRMED",
                width=w,height=height,format="DXGI_FORMAT_B8G8R8A8_UNORM",canonical_dds=f.name,
                vanilla_hashes=[h],shared_hashes=[],legacy_hashes=[],all_hashes=[h],
                notes="Native frame composition. Runtime status is tracked separately."))
    manifest["summary"],_=assets.summarize(roles)
    (dest/"texture_manifest_r2.json").write_bytes(assets.encode(manifest))
    print("New DDS:",len(added),"total:",manifest["summary"]["unique_hashes"])


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("game",type=Path)
    ap.add_argument("new_directory",type=Path)
    args=ap.parse_args()
    export(args.game,args.new_directory)
