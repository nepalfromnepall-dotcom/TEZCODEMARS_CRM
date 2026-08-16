from fastapi import FastAPI, HTTPException, Header, Depends
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import Optional
from pathlib import Path
from datetime import datetime
import hashlib, secrets, json, sqlite3, random, os, re

from database import db, init_db, seed

BASE=Path(__file__).resolve().parent.parent
app=FastAPI(title="TEZCODEMARS CRM", version="1.0.0")
init_db(); seed()

def now(): return datetime.now().isoformat(timespec="seconds")
def pwd(p): return hashlib.sha256(p.encode()).hexdigest()
def user_from_token(token):
    if not token: return None
    with db() as c:
        r=c.execute("""SELECT u.* FROM users u JOIN sessions s ON s.user_id=u.id
                       WHERE s.token=?""",(token,)).fetchone()
        if r: c.execute("UPDATE sessions SET last_seen=? WHERE token=?",(now(),token))
        return dict(r) if r else None

def auth(authorization: Optional[str]=Header(None)):
    token=authorization.replace("Bearer ","") if authorization else None
    u=user_from_token(token)
    if not u: raise HTTPException(401,"Authentication required")
    return u

def role(*roles):
    def dep(u=Depends(auth)):
        if u["role"] not in roles: raise HTTPException(403,"Insufficient permissions")
        return u
    return dep

class Login(BaseModel):
    username:str
    password:str
    remember:bool=False
class Register(BaseModel):
    username:str
    email:str
    password:str

class GoogleLogin(BaseModel):
    credential:str
class Profile(BaseModel):
    email:Optional[str]=None
    avatar:Optional[str]=None
class PasswordChange(BaseModel):
    current:str
    new:str
class AppointmentIn(BaseModel):
    service_id:int; master_id:int; date:str; time:str; notes:str=""
class AppointmentUpdate(BaseModel):
    status:Optional[str]=None; date:Optional[str]=None; time:Optional[str]=None; notes:Optional[str]=None
class MessageIn(BaseModel):
    receiver_id:int; body:str
class RequestIn(BaseModel):
    subject:str; message:str
class GameIn(BaseModel):
    game:str
class SettingsIn(BaseModel):
    data:dict
class ReviewIn(BaseModel):
    master_id:int; rating:int; text:str=""
class InventoryIn(BaseModel):
    product:str; quantity:int; min_stock:int; price:float; supplier:str

@app.get("/api/health")
def health(): return {"ok":True,"service":"TEZCODEMARS CRM"}

@app.post("/api/auth/register")
def register(x:Register):
    if len(x.password)<8: raise HTTPException(400,"Password must contain at least 8 characters")
    with db() as c:
        if c.execute("SELECT 1 FROM users WHERE username=? OR email=?",(x.username,x.email)).fetchone():
            raise HTTPException(409,"Username or email already exists")
        cur=c.execute("INSERT INTO users(username,email,password_hash,role,status,created_at,points) VALUES(?,?,?,?,?,?,?)",
                  (x.username,x.email,pwd(x.password),"client","active",now(),100))
        uid=cur.lastrowid
        c.execute("INSERT INTO bonuses(user_id,amount,reason,created_at) VALUES(?,?,?,?)",(uid,100,"Welcome bonus",now()))
        c.execute("INSERT INTO logs(user_id,action,created_at) VALUES(?,?,?)",(uid,"registration",now()))
    return login_user(uid)

def login_user(uid):
    token=secrets.token_urlsafe(32)
    with db() as c:
        c.execute("INSERT INTO sessions(token,user_id,created_at,last_seen) VALUES(?,?,?,?)",(token,uid,now(),now()))
        c.execute("UPDATE users SET last_login=? WHERE id=?",(now(),uid))
        c.execute("INSERT INTO logs(user_id,action,created_at) VALUES(?,?,?)",(uid,"login",now()))
        u=dict(c.execute("SELECT * FROM users WHERE id=?",(uid,)).fetchone())
    return {"token":token,"user":public_user(u)}


def make_unique_username(email, name=None):
    base=re.sub(r"[^a-zA-Z0-9_]+","",(name or email.split("@")[0])).strip("_") or "guest"
    base=base[:24]
    with db() as c:
        candidate=base; i=1
        while c.execute("SELECT 1 FROM users WHERE username=?",(candidate,)).fetchone():
            i+=1; candidate=f"{base}{i}"
    return candidate

@app.get("/api/auth/google/config")
def google_config():
    return {"client_id":os.getenv("GOOGLE_CLIENT_ID","")}

@app.post("/api/auth/google")
def google_login(x:GoogleLogin):
    client_id=os.getenv("GOOGLE_CLIENT_ID")
    if not client_id: raise HTTPException(503,"Google sign-in is not configured on this deployment")
    try:
        from google.oauth2 import id_token
        from google.auth.transport import requests as google_requests
        info=id_token.verify_oauth2_token(x.credential,google_requests.Request(),client_id)
    except Exception:
        raise HTTPException(401,"Google credential is invalid or expired")
    if info.get("iss") not in ("accounts.google.com","https://accounts.google.com") or not info.get("email_verified"):
        raise HTTPException(401,"Google account email is not verified")
    email=info.get("email"); sub=info.get("sub")
    with db() as c:
        u=c.execute("SELECT * FROM users WHERE google_sub=? OR email=?",(sub,email)).fetchone()
        if u:
            if not u["google_sub"]: c.execute("UPDATE users SET google_sub=? WHERE id=?",(sub,u["id"]))
            uid=u["id"]
        else:
            username=make_unique_username(email,info.get("name"))
            avatar=info.get("picture","")
            cur=c.execute("INSERT INTO users(username,email,password_hash,google_sub,role,status,avatar,created_at,points) VALUES(?,?,?,?,?,?,?,?,?)",
                      (username,email,pwd(secrets.token_urlsafe(32)),sub,"client","active",avatar,now(),100))
            uid=cur.lastrowid
            c.execute("INSERT INTO bonuses(user_id,amount,reason,created_at) VALUES(?,?,?,?)",(uid,100,"Welcome bonus",now()))
            c.execute("INSERT INTO logs(user_id,action,meta,created_at) VALUES(?,?,?,?)",(uid,"google registration",email,now()))
    return login_user(uid)

@app.post("/api/auth/login")
def login(x:Login):
    with db() as c: u=c.execute("SELECT * FROM users WHERE username=?",(x.username,)).fetchone()
    if not u or u["password_hash"]!=pwd(x.password): raise HTTPException(401,"Invalid credentials")
    if u["status"]!="active": raise HTTPException(403,"Account is not active")
    return login_user(u["id"])

@app.post("/api/auth/logout")
def logout(u=Depends(auth), authorization:Optional[str]=Header(None)):
    token=authorization.replace("Bearer ","")
    with db() as c:
        c.execute("DELETE FROM sessions WHERE token=?",(token,))
        c.execute("INSERT INTO logs(user_id,action,created_at) VALUES(?,?,?)",(u["id"],"logout",now()))
    return {"ok":True}

@app.post("/api/auth/logout-everywhere")
def logout_all(u=Depends(auth)):
    with db() as c:
        c.execute("DELETE FROM sessions WHERE user_id=?",(u["id"],))
        c.execute("INSERT INTO logs(user_id,action,created_at) VALUES(?,?,?)",(u["id"],"logout everywhere",now()))
    return {"ok":True}

def public_user(u):
    return {k:u[k] for k in ["id","username","email","role","status","avatar","created_at","last_login","points"]}

@app.get("/api/me")
def me(u=Depends(auth)): return public_user(u)

@app.get("/api/profile")
def profile(u=Depends(auth)):
    with db() as c:
        stats={}
        stats["appointments"]=c.execute("SELECT COUNT(*) FROM appointments WHERE client_id=?",(u["id"],)).fetchone()[0]
        stats["completed"]=c.execute("SELECT COUNT(*) FROM appointments WHERE client_id=? AND status='completed'",(u["id"],)).fetchone()[0]
        stats["messages"]=c.execute("SELECT COUNT(*) FROM messages WHERE sender_id=? OR receiver_id=?",(u["id"],u["id"])).fetchone()[0]
        stats["requests"]=c.execute("SELECT COUNT(*) FROM requests WHERE user_id=?",(u["id"],)).fetchone()[0]
        stats["reviews"]=c.execute("SELECT COUNT(*) FROM reviews WHERE user_id=?",(u["id"],)).fetchone()[0]
        settings=c.execute("SELECT data FROM settings WHERE user_id=?",(u["id"],)).fetchone()
    return {"user":public_user(u),"stats":stats,"privacy":{"profile_public":u["profile_public"],"dm_allowed":u["dm_allowed"],"online_visible":u["online_visible"]},
            "settings":json.loads(settings["data"]) if settings else {}}

@app.put("/api/profile")
def update_profile(x:Profile,u=Depends(auth)):
    with db() as c:
        if x.email:
            c.execute("UPDATE users SET email=? WHERE id=?",(x.email,u["id"]))
        if x.avatar is not None: c.execute("UPDATE users SET avatar=? WHERE id=?",(x.avatar,u["id"]))
        c.execute("INSERT INTO logs(user_id,action,meta,created_at) VALUES(?,?,?,?)",(u["id"],"profile updated","",now()))
    return {"ok":True}

@app.post("/api/profile/password")
def change_password(x:PasswordChange,u=Depends(auth)):
    if len(x.new)<8: raise HTTPException(400,"Password too short")
    with db() as c:
        row=c.execute("SELECT password_hash FROM users WHERE id=?",(u["id"],)).fetchone()
        if row["password_hash"]!=pwd(x.current): raise HTTPException(400,"Current password is incorrect")
        c.execute("UPDATE users SET password_hash=? WHERE id=?",(pwd(x.new),u["id"]))
        c.execute("DELETE FROM sessions WHERE user_id=?",(u["id"],))
    return {"ok":True,"message":"Password changed. Please sign in again."}

@app.get("/api/services")
def services():
    with db() as c: return [dict(r) for r in c.execute("SELECT * FROM services WHERE active=1 ORDER BY price")]
@app.get("/api/masters")
def masters():
    with db() as c: return [dict(r) for r in c.execute("SELECT * FROM masters ORDER BY rating DESC")]
@app.get("/api/appointments")
def appointments(u=Depends(auth)):
    q="""SELECT a.*,s.name service_name,m.name master_name
         FROM appointments a JOIN services s ON s.id=a.service_id JOIN masters m ON m.id=a.master_id"""
    params=[]
    if u["role"]=="client": q+=" WHERE a.client_id=?"; params=[u["id"]]
    elif u["role"]=="master":
        q+=" WHERE m.user_id=?"; params=[u["id"]]
    q+=" ORDER BY a.date,a.time"
    with db() as c: return [dict(r) for r in c.execute(q,params)]
@app.post("/api/appointments")
def create_appointment(x:AppointmentIn,u=Depends(role("client"))):
    with db() as c:
        s=c.execute("SELECT * FROM services WHERE id=? AND active=1",(x.service_id,)).fetchone()
        if not s: raise HTTPException(404,"Service not found")
        busy=c.execute("""SELECT 1 FROM appointments WHERE master_id=? AND date=? AND time=? AND status NOT IN ('cancelled','no-show')""",(x.master_id,x.date,x.time)).fetchone()
        if busy: raise HTTPException(409,"This time is already booked")
        cur=c.execute("""INSERT INTO appointments(client_id,master_id,service_id,date,time,status,price,notes,created_at)
                     VALUES(?,?,?,?,?,?,?,?,?)""",(u["id"],x.master_id,x.service_id,x.date,x.time,"pending",s["price"],x.notes,now()))
        aid=cur.lastrowid
        c.execute("INSERT INTO logs(user_id,action,meta,created_at) VALUES(?,?,?,?)",(u["id"],"appointment created",str(aid),now()))
    return {"id":aid,"message":"Appointment created"}
@app.put("/api/appointments/{aid}")
def update_appointment(aid:int,x:AppointmentUpdate,u=Depends(auth)):
    with db() as c:
        a=c.execute("SELECT * FROM appointments WHERE id=?",(aid,)).fetchone()
        if not a: raise HTTPException(404,"Appointment not found")
        if u.status and u.status not in ["pending","confirmed","completed","cancelled","no-show"]: raise HTTPException(400,"Invalid status")
        if u.date or u.time:
            date=u.date or a["date"]; time=u.time or a["time"]
            busy=c.execute("""SELECT 1 FROM appointments WHERE master_id=? AND date=? AND time=? AND id<>? AND status NOT IN ('cancelled','no-show')""",(a["master_id"],date,time,aid)).fetchone()
            if busy: raise HTTPException(409,"Time unavailable")
        if u.status: c.execute("UPDATE appointments SET status=? WHERE id=?",(u.status,aid))
        if u.date: c.execute("UPDATE appointments SET date=? WHERE id=?",(u.date,aid))
        if u.time: c.execute("UPDATE appointments SET time=? WHERE id=?",(u.time,aid))
        if u.notes is not None: c.execute("UPDATE appointments SET notes=? WHERE id=?",(u.notes,aid))
        c.execute("INSERT INTO logs(user_id,action,meta,created_at) VALUES(?,?,?,?)",(u["id"],"appointment updated",str(aid),now()))
    return {"ok":True}
@app.delete("/api/appointments/{aid}")
def delete_appointment(aid:int,u=Depends(auth)):
    with db() as c:
        a=c.execute("SELECT client_id FROM appointments WHERE id=?",(aid,)).fetchone()
        if not a or (u["role"]=="client" and a["client_id"]!=u["id"]): raise HTTPException(404,"Appointment not found")
        c.execute("UPDATE appointments SET status='cancelled' WHERE id=?",(aid,))
        c.execute("INSERT INTO logs(user_id,action,meta,created_at) VALUES(?,?,?,?)",(u["id"],"appointment cancelled",str(aid),now()))
    return {"ok":True}

@app.get("/api/messages")
def messages(u=Depends(auth)):
    with db() as c:
        rows=c.execute("""SELECT m.*,su.username sender_name,ru.username receiver_name
                          FROM messages m JOIN users su ON su.id=m.sender_id JOIN users ru ON ru.id=m.receiver_id
                          WHERE m.sender_id=? OR m.receiver_id=? ORDER BY m.created_at""",(u["id"],u["id"])).fetchall()
        c.execute("UPDATE messages SET read_at=? WHERE receiver_id=? AND read_at IS NULL",(now(),u["id"]))
    return [dict(r) for r in rows]
@app.get("/api/users")
def users(u=Depends(role("admin","master"))):
    with db() as c: return [public_user(dict(r)) for r in c.execute("SELECT * FROM users ORDER BY created_at DESC")]
@app.post("/api/messages")
def send_message(x:MessageIn,u=Depends(auth)):
    if not x.body.strip(): raise HTTPException(400,"Message cannot be empty")
    with db() as c:
        r=c.execute("SELECT dm_allowed FROM users WHERE id=?",(x.receiver_id,)).fetchone()
        if not r: raise HTTPException(404,"User not found")
        if not r["dm_allowed"] and u["role"]!="admin": raise HTTPException(403,"Direct messages are disabled")
        c.execute("INSERT INTO messages(sender_id,receiver_id,body,created_at) VALUES(?,?,?,?,?)",(u["id"],x.receiver_id,x.body.strip(),now()))
        c.execute("INSERT INTO logs(user_id,action,meta,created_at) VALUES(?,?,?,?)",(u["id"],"message sent",str(x.receiver_id),now()))
    return {"ok":True}
@app.get("/api/requests")
def requests(u=Depends(auth)):
    with db() as c:
        if u["role"]=="admin": rows=c.execute("""SELECT r.*,u.username FROM requests r JOIN users u ON u.id=r.user_id ORDER BY r.created_at DESC""").fetchall()
        else: rows=c.execute("SELECT * FROM requests WHERE user_id=? ORDER BY created_at DESC",(u["id"],)).fetchall()
    return [dict(r) for r in rows]
@app.post("/api/requests")
def create_request(x:RequestIn,u=Depends(auth)):
    with db() as c:
        cur=c.execute("INSERT INTO requests(user_id,subject,message,status,created_at) VALUES(?,?,?,?,?)",(u["id"],x.subject,x.message,"New",now()))
        rid=cur.lastrowid
        c.execute("INSERT INTO logs(user_id,action,meta,created_at) VALUES(?,?,?,?)",(u["id"],"request created",str(rid),now()))
    return {"id":rid}
@app.get("/api/bonuses")
def bonuses(u=Depends(auth)):
    with db() as c: return {"points":u["points"],"history":[dict(r) for r in c.execute("SELECT * FROM bonuses WHERE user_id=? ORDER BY created_at DESC",(u["id"],))]}
@app.post("/api/game/spin")
def spin(x:GameIn,u=Depends(auth)):
    if x.game not in ["wheel","quiz"]: raise HTTPException(400,"Unknown game")
    with db() as c:
        today=c.execute("SELECT COUNT(*) FROM game_results WHERE user_id=? AND game=? AND date(created_at)=date('now')",(u["id"],x.game)).fetchone()[0]
        if today: raise HTTPException(429,"You have already played today")
        result=random.choice(["5%","10%","15%","20%","Free service"]) if x.game=="wheel" else random.choice(["Classic Cut 5%","Beard Sculpt 10%","Bonus 100 points"])
        c.execute("INSERT INTO game_results(user_id,game,result,created_at) VALUES(?,?,?,?)",(u["id"],x.game,result,now()))
        if result=="20%": c.execute("UPDATE users SET points=points+50 WHERE id=?",(u["id"],))
    return {"result":result}

@app.get("/api/reviews")
def reviews():
    with db() as c: return [dict(r) for r in c.execute("""SELECT r.*,u.username,m.name master_name FROM reviews r
        JOIN users u ON u.id=r.user_id LEFT JOIN masters m ON m.id=r.master_id ORDER BY r.created_at DESC""")]
@app.post("/api/reviews")
def review(x:ReviewIn,u=Depends(auth)):
    if not 1<=x.rating<=5: raise HTTPException(400,"Rating 1-5")
    with db() as c: c.execute("INSERT INTO reviews(user_id,master_id,rating,text,created_at) VALUES(?,?,?,?,?)",(u["id"],x.master_id,x.rating,x.text,now()))
    return {"ok":True}
@app.get("/api/promocodes")
def promo():
    with db() as c: return [dict(r) for r in c.execute("SELECT * FROM promocodes WHERE active=1")]
@app.get("/api/notifications")
def notifications(u=Depends(auth)):
    with db() as c: return [dict(r) for r in c.execute("SELECT * FROM notifications WHERE user_id=? ORDER BY created_at DESC",(u["id"],))]
@app.post("/api/settings")
def save_settings(x:SettingsIn,u=Depends(auth)):
    with db() as c:
        c.execute("""INSERT INTO settings(user_id,data) VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET data=excluded.data""",(u["id"],json.dumps(x.data,ensure_ascii=False)))
        c.execute("INSERT INTO logs(user_id,action,meta,created_at) VALUES(?,?,?,?)",(u["id"],"settings changed","",now()))
    return {"ok":True}
@app.get("/api/admin/dashboard")
def admin_dashboard(u=Depends(role("admin"))):
    with db() as c:
        q=lambda s:c.execute(s).fetchone()[0]
        return {"users":q("SELECT COUNT(*) FROM users"),"visitors":q("SELECT SUM(visitors) FROM analytics"),
                "requests":q("SELECT COUNT(*) FROM requests"),"messages":q("SELECT COUNT(*) FROM messages"),
                "appointments":q("SELECT COUNT(*) FROM appointments"),"revenue":q("SELECT COALESCE(SUM(revenue),0) FROM analytics"),
                "cancelled":q("SELECT COUNT(*) FROM appointments WHERE status='cancelled'"),
                "no_shows":q("SELECT COUNT(*) FROM appointments WHERE status='no-show'")}
@app.get("/api/admin/analytics")
def admin_analytics(u=Depends(role("admin"))):
    with db() as c: return [dict(r) for r in c.execute("SELECT * FROM analytics ORDER BY day")]
@app.get("/api/admin/logs")
def admin_logs(u=Depends(role("admin"))):
    with db() as c: return [dict(r) for r in c.execute("""SELECT l.*,u.username FROM logs l LEFT JOIN users u ON u.id=l.user_id ORDER BY l.created_at DESC LIMIT 100""")]
@app.get("/api/admin/inventory")
def admin_inventory(u=Depends(role("admin"))):
    with db() as c: return [dict(r) for r in c.execute("SELECT * FROM inventory ORDER BY status DESC,product")]
@app.post("/api/admin/inventory")
def add_inventory(x:InventoryIn,u=Depends(role("admin"))):
    status="low" if x.quantity<x.min_stock else "ok"
    with db() as c: c.execute("INSERT INTO inventory(product,quantity,min_stock,price,supplier,status) VALUES(?,?,?,?,?,?)",(x.product,x.quantity,x.min_stock,x.price,x.supplier,status))
    return {"ok":True}
@app.get("/api/admin/messages")
def admin_messages(u=Depends(role("admin"))):
    with db() as c: return [dict(r) for r in c.execute("""SELECT m.*,su.username sender_name,ru.username receiver_name FROM messages m
      JOIN users su ON su.id=m.sender_id JOIN users ru ON ru.id=m.receiver_id ORDER BY m.created_at DESC LIMIT 100""")]
@app.put("/api/admin/users/{uid}/status")
def set_user_status(uid:int,u=Depends(role("admin"))):
    with db() as c:
        row=c.execute("SELECT status FROM users WHERE id=?",(uid,)).fetchone()
        if not row: raise HTTPException(404,"User not found")
        new="disabled" if row["status"]=="active" else "active"
        c.execute("UPDATE users SET status=? WHERE id=?",(new,uid))
        c.execute("INSERT INTO logs(user_id,action,meta,created_at) VALUES(?,?,?,?)",(u["id"],"admin status change",f"{uid}:{new}",now()))
    return {"status":new}

@app.get("/")
def frontend_index():
    return FileResponse(BASE / "index.html")
@app.get("/style.css")
def frontend_css():
    return FileResponse(BASE / "style.css", media_type="text/css")
@app.get("/app.js")
def frontend_js():
    return FileResponse(BASE / "app.js", media_type="application/javascript")

