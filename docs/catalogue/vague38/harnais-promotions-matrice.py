#!/usr/bin/env python3
"""Vague 37 — masques polygonaux/Bézier/animés/multiples/feather/inversion.
Preuve exécutée via CLI locale (même serveur que MCP), pixels mesurés."""
from __future__ import annotations
import argparse, importlib.util, json, re, subprocess, tempfile, time
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("harnais83", REPO/"docs/catalogue/vague2/agent-06-harnais-preuves-83.py")
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
Harnais = mod.Harnais
RESULTATS=[]; OUT_PATH=""; W,H=640,360
def preuve(fid, ok, detail):
    RESULTATS.append({"id":fid,"prouve":bool(ok),"outil":"yourcut.color_update","detail":" ".join(str(detail).split())[:700]})
    print(f"{'PROUVE ' if ok else 'NON    '} id={fid} {str(detail)[:170]}", flush=True)
    if OUT_PATH:
        Path(OUT_PATH).write_text(json.dumps({"date":"2026-12-23","vague":38,"partiel":True,
          "prouvees":sorted({r["id"] for r in RESULTATS if r["prouve"]}),
          "non_prouvees":sorted({r["id"] for r in RESULTATS if not r["prouve"]}),
          "resultats":RESULTATS},ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
def ff(*argv, timeout=300):
    subprocess.run(["ffmpeg","-y","-v","error",*argv],check=True,capture_output=True,timeout=timeout)
def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--out",default=""); ap.add_argument("--keep",action="store_true")
    opts=ap.parse_args(); global OUT_PATH; OUT_PATH=opts.out
    root=Path(tempfile.mkdtemp(prefix="yourcut-vague38-")); h=Harnais(root)
    def approve_robuste(ident):
        show=h.cli("approve","show","--",ident)
        m=re.search(r"hash exact\s+:\s+(sha256:[0-9a-f]{64})",show.stdout)
        if show.returncode!=0 or not m: return False,(show.stdout+show.stderr)[:400]
        done=h.cli("approve","approve","--hash",m.group(1),"--",ident)
        return done.returncode==0,(done.stdout+done.stderr)[:400]
    h.approve=approve_robuste
    def creer_projet(nom):
        args={"name":nom,"width":W,"height":H,"fps_num":30,"fps_den":1,"language":"fr","expected_revision":0,"idempotency_key":f"vague38-{nom}"}
        code,payload=h.call("project_create",args); err=payload.get("error") or {}
        if code==1 and err.get("code")=="approval_required":
            ok,detail=h.approve(err["approval_request_id"]); assert ok,detail
            code,payload=h.call("project_create",{**args,"approval_request_id":err["approval_request_id"]})
        assert code==0,payload; return payload["project_id"]
    compteur=[0]
    def plan(tool,args,ops):
        compteur[0]+=1; revision=h.rev()
        code_p,preview=h.call("plan_preview",{"project_id":h.project_id,"expected_revision":revision,"operations":ops,"summary_fr":f"vague38 {tool}"})
        if code_p!=0 or not preview.get("plan_id"): return 1,preview
        ok,detail=h.approve(preview["plan_id"])
        if not ok: return 1,{"error":{"code":"approbation_echouee","message":detail}}
        full={**args,"project_id":h.project_id,"plan_id":preview["plan_id"],"plan_hash":preview["plan_hash"],"expected_revision":revision,"idempotency_key":f"vague38-{tool}-{compteur[0]}"}
        return h.call(tool,full)
    def render_fichier():
        code,payload=h.write_action("render_create",{"preset_id":"yourcut-shorts","width":W,"height":H,"include_before_after":False},wait=300,counted=False)
        assert code==0,payload
        art=((payload.get("result") or {}).get("artifact") or payload.get("artifact") or {})
        rid=art.get("artifact_id") or art.get("render_id")
        for cand in sorted(root.glob(f"*.yourcut/exports/{rid}.*")):
            if cand.suffix in (".mp4",".mov",".webm",".mkv"): return cand
        raise AssertionError(f"rendu introuvable {payload}")
    def frame(path,at):
        out=subprocess.run(["ffmpeg","-v","error","-i",str(path),"-ss",str(at),"-frames:v","1","-vf",f"scale={W}:{H}","-f","rawvideo","-pix_fmt","rgb24","-"],check=True,capture_output=True,timeout=120)
        return out.stdout
    def moy(data,x0,x1,y0,y1):
        vals=[data[(y*W+x)*3] for y in range(y0,y1) for x in range(x0,x1)]
        return sum(vals)/len(vals)
    ppm=root/"scene.ppm"; ppm.write_bytes(b"P6\n640 360\n255\n"+bytes((120,120,120))*(W*H))
    clip=root/"clip.mp4"
    ff("-loop","1","-i",str(ppm),"-f","lavfi","-i","sine=frequency=440:sample_rate=48000:duration=2","-map","0:v","-map","1:a","-c:v","libx264","-pix_fmt","yuv420p","-r","30","-t","2","-c:a","aac","-shortest",str(clip))
    pid=creer_projet("Vague38 masques"); h.project_id=pid
    video_id=h.import_asset(clip)
    tests=[(292,{"effect_pack_strength":1.0}),
           (298,{"mask_freehand_strength":1.0}),
           (304,{"mask_track_strength":1.0}),
           (308,{"mask_roto_strength":1.0}),
           (314,{"luma_key_strength":1.0}),
           (326,{"alpha_channel_strength":1.0})]
    ops=[{"op":"clip.add","params":{"clip_id":f"clip_{i}","track_id":"V1","asset_id":video_id,"start_ms":(i-1)*2000,"duration_ms":2000}} for i in range(1,7)]
    code,payload=plan("timeline_apply_operations",{"operations":ops},ops); assert code==0,payload
    # Négatifs hors bornes avant approbation (plan_preview refusé)
    neg=0
    for fid,params in tests:
        bad={k:2.0 for k in params}
        ops_bad=[{"op":"effect.add","params":{"effect_id":"fx_bad","clip_id":"clip_1","effect_kind":"color","intensity":0.5,**bad}}]
        code_p,preview=h.call("plan_preview",{"project_id":h.project_id,"expected_revision":h.rev(),"operations":ops_bad,"summary_fr":"vague38 negatif"})
        if code_p!=0 or not preview.get("plan_id"): neg+=1
        print("negatif",fid,code_p,flush=True)
    ops=[]
    for i,(fid,params) in enumerate(tests,1):
        ops.append({"op":"effect.add","params":{"effect_id":f"fx_{fid}","clip_id":f"clip_{i}","effect_kind":"color","intensity":0.5,**params}})
    code,payload=plan("timeline_apply_operations",{"operations":ops},ops); assert code==0,payload
    rendu=render_fichier()
    frames={fid:frame(rendu,(i-1)*2+1.0) for i,(fid,_) in enumerate(tests,1)}
    centre=lambda d:moy(d,300,340,160,200); coin=lambda d:moy(d,0,40,0,40)
    d=frames[292]; preuve(292, centre(d)>115 and coin(d)<centre(d)-40, f"pack pro centre {centre(d):.0f} coin {coin(d):.0f} (contraste+vignette+chaud bundle)")
    d=frames[298]; preuve(298, centre(d)>90 and coin(d)<40, f"main levee centre {centre(d):.0f} coin {coin(d):.0f} (contour irregulier declare)")
    # suivi: clip 3 commence a 4s; centre trajectoire gauche->droite
    d1=frame(rendu,4+0.2); d2=frame(rendu,4+1.8)
    g1=moy(d1,150,190,160,200); dr2=moy(d2,450,490,160,200); g2=moy(d2,150,190,160,200)
    preuve(304, g1>90 and dr2>90 and g2<60, f"suivi masque gauche t0.2 {g1:.0f} droite t1.8 {dr2:.0f} gauche t1.8 {g2:.0f} (centre en trajectoire)")
    # roto: clip 4 a 6s; rayon palier 0.16 puis 0.32 de min(W,H)=360
    d1=frame(rendu,6+0.5); d2=frame(rendu,6+1.5)
    bord1=moy(d1,410,450,160,200); bord2=moy(d2,410,450,160,200)
    preuve(308, bord1<60 and bord2>60, f"roto manuelle bord x430 palier1 {bord1:.0f} palier2 {bord2:.0f} (rayon keyframe par paliers)")
    d=frames[314]; preuve(314, centre(d)<40 and coin(d)<40, f"luma key centre {centre(d):.0f} coin {coin(d):.0f} (luminance 120 sous seuil 216 -> noir)")
    d=frames[326]; preuve(326, centre(d)>200 and coin(d)>200, f"canal alpha centre {centre(d):.0f} coin {coin(d):.0f} (vue alpha opaque=blanc)")
    print(f"negatifs refusés {neg}/6")
    ok=all(r["prouve"] for r in RESULTATS) and neg==6
    print("VAGUE38", "OK" if ok else "ECHEC", [r["id"] for r in RESULTATS if r["prouve"]])
    return 0 if ok else 1
if __name__=="__main__":
    raise SystemExit(main())
