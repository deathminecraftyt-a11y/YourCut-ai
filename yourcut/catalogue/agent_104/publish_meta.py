"""Agent 104 - logique pure publication (907-915), stdlib, aucun reseau/shell.

Mots-cles/tags/chapitres derives du titre+transcription (captions), plan/
edition miniature (safe-zone Shorts du skill captions), apercu, programmation,
calendrier et file. Aucune publication reelle: approbation contenu exact
(yourcut/export/publish.py) + compte plateforme requis en aval.
"""
from __future__ import annotations
import re, unicodedata
from collections import Counter
from datetime import datetime, timezone

STOP=set("le la les de des du un une et en a au aux pour par sur dans que qui est sont avec sans plus tres ce cette ces il elle nous vous ils elles je tu on ne pas se sa son ses leur leurs mais ou donc car comme quand tout tous toute toutes meme aussi alors the a an and or of to in on for with is are be this that it as at by from your you we".split())
ASSET=re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,63}$")
PLATFORMS={"youtube":(1280,720),"shorts":(1080,1920),"tiktok":(1080,1920),"instagram":(1080,1350)}

def _fold(s): return unicodedata.normalize("NFKD",s.lower()).encode("ascii","ignore").decode()
def _tokens(text):
    return [t for t in re.findall(r"[a-z0-9]{3,}",_fold(text or "")) if t not in STOP and not t.isdigit()]

def generate_keywords(title, transcript="", limit=15):
    """907: frequences titre x3 + transcription, bigrams repetes, deterministe."""
    if not (title or "").strip(): raise ValueError("titre requis")
    if not 1<=limit<=30: raise ValueError("limit 1..30")
    toks=_tokens(title)*3+_tokens(transcript)
    counts=Counter(toks)
    seq=_tokens(title+" "+(transcript or ""))
    counts.update({f"{a} {b}":c for (a,b),c in Counter(zip(seq,seq[1:])).items() if c>=2})
    ranked=sorted(counts.items(),key=lambda kv:(-kv[1],kv[0]))
    return {"keywords":[k for k,_ in ranked[:limit]],
            "scores":{k:c for k,c in ranked[:limit]},"source":"titre+transcription_locale",
            "approval_required":True}

def generate_tags(title, transcript="", limit=15, max_chars=500):
    """908: tags plateforme (sans #) + hashtags; plafond caracteres type YouTube."""
    kw=generate_keywords(title,transcript,limit=30)["keywords"]
    tags,total=[],[0]
    for k in kw:
        if len(tags)>=limit: break
        if total[0]+len(k)+(1 if tags else 0)>max_chars: continue
        tags.append(k); total[0]+=len(k)+(1 if len(tags)>1 else 0)
    return {"tags":tags,"hashtags":["#"+re.sub(r"[^a-z0-9]","",_fold(t)) for t in tags],
            "total_chars":total[0],"max_chars":max_chars,"approval_required":True}

def _fmt(s):
    s=int(s); return f"{s//3600}:{(s%3600)//60:02d}:{s%60:02d}" if s>=3600 else f"{s//60}:{s%60:02d}"

def generate_chapters(markers, duration_s):
    """909: markers=[{at_s,title}]; regles YouTube: 0:00, >=3, >=10s entre chapitres."""
    if duration_s<=0: raise ValueError("duration_s > 0")
    items=sorted((float(m["at_s"]),str(m["title"]).strip()) for m in markers)
    if not items or any(not t for _,t in items): raise ValueError("marqueurs titrés requis")
    if items[0][0]!=0: items=[(0.0,items[0][1])]+[(a,t) for a,t in items if a>0]
    kept=[]
    for at,t in items:
        if at<0 or at>=duration_s: raise ValueError("chapitre hors duree")
        if kept and at-kept[-1][0]<10: continue
        kept.append((at,t[:100]))
    chapters=[{"at_s":a,"timecode":_fmt(a),"title":t} for a,t in kept]
    return {"chapters":chapters,"description_block":"\n".join(f"{c['timecode']} {c['title']}" for c in chapters),
            "youtube_valid":len(chapters)>=3,"approval_required":True}

def plan_thumbnail(asset_id, platform="youtube", headline="", at_s=0.0):
    """910: plan seulement (aucun rendu image ici); texte court, safe-zone captions."""
    if not ASSET.match(asset_id or ""): raise ValueError("asset_id seulement, jamais un chemin")
    if platform not in PLATFORMS: raise ValueError(f"plateformes: {sorted(PLATFORMS)}")
    words=(headline or "").split()
    if len(words)>6 or len(headline)>60: raise ValueError("miniature: <=6 mots, <=60 caracteres")
    if at_s<0: raise ValueError("at_s >= 0")
    w,h=PLATFORMS[platform]
    return {"asset_id":asset_id,"platform":platform,"width":w,"height":h,"at_s":float(at_s),
            "headline":headline.upper(),"engine":"moteur_image_separe_a_brancher",
            "safe_zone":{"right_pct":16,"bottom_pct":25,"top_pct":8} if h>w else {"bottom_pct":10},
            "approval_required":True,"rendered":False}

def edit_thumbnail(plan, headline=None, crop=None, brightness=None):
    """911: edition declarative validee, retourne nouveau plan (immutable-ish)."""
    out=dict(plan)
    if headline is not None:
        out=plan_thumbnail(plan["asset_id"],plan["platform"],headline,plan["at_s"])
    if crop is not None:
        if len(crop)!=4 or any(not 0<=float(v)<=1 for v in crop) or crop[2]<=crop[0] or crop[3]<=crop[1]:
            raise ValueError("crop normalise [x0,y0,x1,y1] croissant")
        out["crop"]=[float(v) for v in crop]
    if brightness is not None:
        if not -1<=float(brightness)<=1: raise ValueError("brightness -1..1")
        out["brightness"]=float(brightness)
    out["rendered"]=False; return out

def preview_publication(title, description, platform, visibility="private", tags=(), chapters=(), thumbnail=None):
    """912: carte apercu + controles; lie a publish_preview (hash contenu exact)."""
    if platform not in PLATFORMS: raise ValueError(f"plateformes: {sorted(PLATFORMS)}")
    if visibility not in ("private","unlisted","public"): raise ValueError("visibility invalide")
    issues=[]
    if not (title or "").strip(): issues.append("titre_vide")
    if len(title or "")>100: issues.append("titre_trop_long_100")
    if len(description or "")>5000: issues.append("description_trop_longue_5000")
    if sum(len(t) for t in tags)>500: issues.append("tags_plus_500_caracteres")
    if chapters and len(chapters)<3: issues.append("chapitres_moins_de_3")
    if thumbnail is None: issues.append("miniature_absente")
    return {"platform":platform,"title":title,"description":description,"visibility":visibility,
            "tags":list(tags),"chapters":list(chapters),"thumbnail":thumbnail,
            "issues":issues,"ready_for_approval":not issues,
            "next":"yourcut.export.publish.publish_preview puis approbation exacte"}

def _dt(v):
    d=datetime.fromisoformat(str(v).replace("Z","+00:00"))
    if d.tzinfo is None: raise ValueError("datetime avec fuseau requis (ex 2026-12-24T13:00:00+01:00)")
    return d.astimezone(timezone.utc)

def schedule_publication(asset_id, platform, publish_at, now, approved=False):
    """913: plan programme; jamais d'envoi sans approbation+compte plateforme."""
    if not ASSET.match(asset_id or ""): raise ValueError("asset_id seulement")
    if platform not in PLATFORMS: raise ValueError(f"plateformes: {sorted(PLATFORMS)}")
    when,ref=_dt(publish_at),_dt(now)
    if when<=ref: raise ValueError("publish_at doit etre dans le futur")
    return {"asset_id":asset_id,"platform":platform,"publish_at_utc":when.isoformat(),
            "status":"scheduled" if approved else "awaiting_approval",
            "approval_required":not approved,"engine":"api_plateforme_a_brancher"}

def editorial_calendar(scheduled):
    """914: regroupement par jour UTC, trie, conflits meme plateforme/heure signales."""
    days,seen,conflicts={},set(),[]
    for s in sorted(scheduled,key=lambda x:x["publish_at_utc"]):
        day=s["publish_at_utc"][:10]; days.setdefault(day,[]).append(s)
        key=(s["platform"],s["publish_at_utc"])
        if key in seen: conflicts.append({"platform":key[0],"publish_at_utc":key[1]})
        seen.add(key)
    return {"days":days,"count":len(scheduled),"conflicts":conflicts}

def publication_queue(scheduled, now):
    """915: file triee, dus vs a venir; aucun envoi automatique."""
    ref=_dt(now); items=sorted(scheduled,key=lambda x:x["publish_at_utc"])
    return {"due":[s for s in items if _dt(s["publish_at_utc"])<=ref and s["status"]=="scheduled"],
            "upcoming":[s for s in items if _dt(s["publish_at_utc"])>ref],
            "blocked_approval":[s for s in items if s["status"]!="scheduled"],
            "auto_publish":False}
