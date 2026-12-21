"""Agent 042 — Animation procédurale/physique, pure logique stdlib.
Sécurité (skill vibe-coding): expressions via AST whitelist, aucun eval/exec,
aucun shell, scripts = DSL déclaratif validé, asset_id seulement en amont.
QA (browser-qa): pas d'UI ici; intégration UI/render à auditer séparément.
"""
import ast, math, random
__all__=["eval_expression","procedural_value","run_animation_script","simulate_particles","simulate_physics","apply_gravity","resolve_collisions","spring_step","deform_character"]

_FUNCS={"sin":math.sin,"cos":math.cos,"tan":math.tan,"abs":abs,"min":min,"max":max,"sqrt":math.sqrt,"floor":math.floor,"ceil":math.ceil,"clamp":lambda x,a,b:max(a,min(b,x)),"lerp":lambda a,b,t:a+(b-a)*t}
_OPS={ast.Add:lambda a,b:a+b,ast.Sub:lambda a,b:a-b,ast.Mult:lambda a,b:a*b,ast.Div:lambda a,b:a/b,ast.Mod:lambda a,b:a%b,ast.Pow:lambda a,b:a**b,ast.USub:lambda a:-a,ast.UAdd:lambda a:+a}
def eval_expression(expr:str, variables:dict)->float:
    if len(expr)>500: raise ValueError("expression too long")
    tree=ast.parse(expr,mode="eval")
    def ev(n):
        if isinstance(n,ast.Expression): return ev(n.body)
        if isinstance(n,ast.Constant) and isinstance(n.value,(int,float)): return float(n.value)
        if isinstance(n,ast.Name):
            if n.id in variables: return float(variables[n.id])
            if n.id in ("pi","tau","e"): return getattr(math,n.id)
            raise ValueError(f"unknown variable {n.id}")
        if isinstance(n,ast.BinOp) and type(n.op) in _OPS: return _OPS[type(n.op)](ev(n.left),ev(n.right))
        if isinstance(n,ast.UnaryOp) and type(n.op) in _OPS: return _OPS[type(n.op)](ev(n.operand))
        if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id in _FUNCS and not n.keywords:
            return float(_FUNCS[n.func.id](*[ev(a) for a in n.args]))
        raise ValueError(f"forbidden node {type(n).__name__}")
    return float(ev(tree))

def procedural_value(kind:str,t:float,seed:int=0,amplitude:float=1.0,frequency:float=1.0)->float:
    if kind=="sine": return amplitude*math.sin(2*math.pi*frequency*t)
    if kind=="noise": # deterministic value noise, smoothstep interp
        x=t*frequency; i=math.floor(x); f=x-i; u=f*f*(3-2*f)
        r=lambda k: random.Random(seed*1000003+k).uniform(-1,1)
        return amplitude*(r(i)*(1-u)+r(i+1)*u)
    if kind=="bounce": return amplitude*abs(math.sin(math.pi*frequency*t))
    if kind=="pulse": return amplitude*(1.0 if (t*frequency)%1<0.5 else 0.0)
    raise ValueError(kind)

def run_animation_script(steps:list,times:list)->list:
    """DSL déclaratif: [{'property':str,'expression':str}] -> frames. Aucun code arbitraire."""
    out=[]
    for t in times:
        frame={"time":float(t)}
        for s in steps:
            if set(s)-{"property","expression"}: raise ValueError("unknown keys")
            frame[str(s["property"])]=eval_expression(str(s["expression"]),{"time":float(t),"frame":float(t*30)})
        out.append(frame)
    return out

def apply_gravity(vel:tuple,gravity:float,dt:float)->tuple:
    return (vel[0],vel[1]+gravity*dt)

def resolve_collisions(pos:tuple,vel:tuple,radius:float,bounds:tuple,restitution:float=0.8):
    (x,y),(vx,vy)=pos,vel; minx,miny,maxx,maxy=bounds
    if x-radius<minx: x,vx=minx+radius,abs(vx)*restitution
    if x+radius>maxx: x,vx=maxx-radius,-abs(vx)*restitution
    if y-radius<miny: y,vy=miny+radius,abs(vy)*restitution
    if y+radius>maxy: y,vy=maxy-radius,-abs(vy)*restitution
    return (x,y),(vx,vy)

def simulate_physics(pos=(0.,0.),vel=(0.,0.),gravity=-9.81,dt=1/30,steps=30,radius=0.1,bounds=None,restitution=0.8)->list:
    frames=[]; p,v=tuple(map(float,pos)),tuple(map(float,vel))
    for i in range(steps):
        v=apply_gravity(v,gravity,dt); p=(p[0]+v[0]*dt,p[1]+v[1]*dt)
        if bounds: p,v=resolve_collisions(p,v,radius,bounds,restitution)
        frames.append({"step":i,"position":p,"velocity":v})
    return frames

def simulate_particles(count:int,seed:int=0,steps:int=30,dt:float=1/30,gravity:float=-9.81,spread:float=1.0,life:float=2.0)->list:
    if not 0<count<=10000: raise ValueError("count 1..10000")
    rng=random.Random(seed); ps=[{"p":(0.,0.),"v":(rng.uniform(-spread,spread),rng.uniform(0,spread)),"age":0.} for _ in range(count)]
    frames=[]
    for i in range(steps):
        alive=[]
        for q in ps:
            if q["age"]>=life: continue
            q["v"]=apply_gravity(q["v"],gravity,dt); q["p"]=(q["p"][0]+q["v"][0]*dt,q["p"][1]+q["v"][1]*dt); q["age"]+=dt; alive.append(q["p"])
        frames.append({"step":i,"positions":alive})
    return frames

def spring_step(value:float,velocity:float,target:float,stiffness:float=100.,damping:float=10.,mass:float=1.,dt:float=1/60):
    if mass<=0: raise ValueError("mass>0")
    a=(-stiffness*(value-target)-damping*velocity)/mass; v=velocity+a*dt; return value+v*dt,v

def deform_character(points:list,bones:list)->list:
    """Linear-blend skinning 2D: bones=[{pivot,angle_deg,weight}] poids normalisés par point via weights list parallèle si fourni."""
    out=[]
    for pt in points:
        x,y=float(pt[0]),float(pt[1]); weights=pt[2] if len(pt)>2 else [1/len(bones)]*len(bones)
        if len(weights)!=len(bones): raise ValueError("weights/bones mismatch")
        s=sum(weights) or 1; nx=ny=0.
        for w,b in zip(weights,bones):
            a=math.radians(float(b.get("angle_deg",0))); px,py=b.get("pivot",(0,0)); dx,dy=x-px,y-py
            nx+=w/s*(px+dx*math.cos(a)-dy*math.sin(a)+float(b.get("dx",0)))
            ny+=w/s*(py+dx*math.sin(a)+dy*math.cos(a)+float(b.get("dy",0)))
        out.append((nx,ny))
    return out
