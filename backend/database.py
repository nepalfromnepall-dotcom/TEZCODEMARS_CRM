from pathlib import Path
import sqlite3
import hashlib
from contextlib import contextmanager

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "data" / "crm.db"

def connect():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

@contextmanager
def db():
    conn = connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()

def init_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(
          id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL,
          email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL,
          google_sub TEXT UNIQUE,
          role TEXT NOT NULL DEFAULT 'client', status TEXT NOT NULL DEFAULT 'active',
          avatar TEXT DEFAULT '', created_at TEXT NOT NULL, last_login TEXT,
          points INTEGER DEFAULT 120, profile_public INTEGER DEFAULT 1,
          dm_allowed INTEGER DEFAULT 1, online_visible INTEGER DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS sessions(
          token TEXT PRIMARY KEY, user_id INTEGER NOT NULL, created_at TEXT NOT NULL,
          last_seen TEXT NOT NULL, FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS services(
          id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, description TEXT,
          duration INTEGER NOT NULL, price REAL NOT NULL, rating REAL DEFAULT 5,
          active INTEGER DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS masters(
          id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, name TEXT NOT NULL,
          specialization TEXT, rating REAL DEFAULT 5, experience INTEGER DEFAULT 1,
          completed_orders INTEGER DEFAULT 0, bio TEXT DEFAULT '',
          FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE SET NULL
        );
        CREATE TABLE IF NOT EXISTS appointments(
          id INTEGER PRIMARY KEY AUTOINCREMENT, client_id INTEGER NOT NULL, master_id INTEGER NOT NULL,
          service_id INTEGER NOT NULL, date TEXT NOT NULL, time TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'pending', price REAL NOT NULL, notes TEXT DEFAULT '',
          created_at TEXT NOT NULL, FOREIGN KEY(client_id) REFERENCES users(id),
          FOREIGN KEY(master_id) REFERENCES masters(id), FOREIGN KEY(service_id) REFERENCES services(id)
        );
        CREATE TABLE IF NOT EXISTS messages(
          id INTEGER PRIMARY KEY AUTOINCREMENT, sender_id INTEGER NOT NULL, receiver_id INTEGER NOT NULL,
          body TEXT NOT NULL, created_at TEXT NOT NULL, read_at TEXT,
          FOREIGN KEY(sender_id) REFERENCES users(id), FOREIGN KEY(receiver_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS requests(
          id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, subject TEXT NOT NULL,
          message TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'New', created_at TEXT NOT NULL,
          updated_at TEXT, FOREIGN KEY(user_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS reviews(
          id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, master_id INTEGER,
          rating INTEGER NOT NULL, text TEXT DEFAULT '', created_at TEXT NOT NULL,
          FOREIGN KEY(user_id) REFERENCES users(id), FOREIGN KEY(master_id) REFERENCES masters(id)
        );
        CREATE TABLE IF NOT EXISTS notifications(
          id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, title TEXT NOT NULL,
          body TEXT NOT NULL, kind TEXT DEFAULT 'info', read_at TEXT, created_at TEXT NOT NULL,
          FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS inventory(
          id INTEGER PRIMARY KEY AUTOINCREMENT, product TEXT NOT NULL, quantity INTEGER NOT NULL,
          min_stock INTEGER NOT NULL, price REAL NOT NULL, supplier TEXT, status TEXT DEFAULT 'ok'
        );
        CREATE TABLE IF NOT EXISTS analytics(
          id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT NOT NULL, visitors INTEGER DEFAULT 0,
          registered INTEGER DEFAULT 0, active_users INTEGER DEFAULT 0, messages INTEGER DEFAULT 0,
          appointments INTEGER DEFAULT 0, revenue REAL DEFAULT 0, cancelled INTEGER DEFAULT 0,
          no_shows INTEGER DEFAULT 0, likes INTEGER DEFAULT 0, dislikes INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS logs(
          id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, action TEXT NOT NULL,
          meta TEXT DEFAULT '', created_at TEXT NOT NULL, FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE SET NULL
        );
        CREATE TABLE IF NOT EXISTS bonuses(
          id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, amount INTEGER NOT NULL,
          reason TEXT NOT NULL, created_at TEXT NOT NULL, FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS promocodes(
          id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT UNIQUE NOT NULL, title TEXT NOT NULL,
          discount INTEGER NOT NULL, uses_left INTEGER NOT NULL, active INTEGER DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS game_results(
          id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, game TEXT NOT NULL,
          result TEXT NOT NULL, created_at TEXT NOT NULL, FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS settings(
          user_id INTEGER PRIMARY KEY, data TEXT NOT NULL,
          FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );
        """)
        cols=[r[1] for r in c.execute("PRAGMA table_info(users)").fetchall()]
        if "google_sub" not in cols:
            c.execute("ALTER TABLE users ADD COLUMN google_sub TEXT")

def seed():
    import datetime, random
    now = datetime.datetime.now().isoformat(timespec="seconds")
    def ph(p): return hashlib.sha256(p.encode()).hexdigest()
    with db() as c:
        if c.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
            return
        users = [
            ("Admin","admin@tezcodemars.local",ph("Admin00000000"),"admin"),
            ("Botir","botir@tezcodemars.local",ph("Botir00000000"),"master"),
            ("Akmal","akmal@example.local",ph("Client00000000"),"client"),
            ("Dilnoza","dilnoza@example.local",ph("Client00000000"),"client"),
            ("Sardor","sardor@example.local",ph("Client00000000"),"client"),
        ]
        ids={}
        for u in users:
            cur=c.execute("INSERT INTO users(username,email,password_hash,role,status,created_at,last_login,points) VALUES(?,?,?,?,?,?,?,?)",
                      (*u,"active",now,now,350 if u[0]=="Akmal" else 180))
            ids[u[0]]=cur.lastrowid
        services=[
            ("Classic Cut","Precision cut, wash and finish.",45,70000,4.9),
            ("Skin Fade","Clean fade with hot towel finish.",55,90000,4.9),
            ("Beard Sculpt","Shape, trim and premium beard care.",35,55000,4.8),
            ("Cut + Beard","Complete signature grooming session.",75,120000,5.0),
            ("Kids Cut","Careful, comfortable cut for young guests.",35,60000,4.8),
            ("Hair Styling","Styling for events and special occasions.",40,80000,4.9),
        ]
        for s in services:
            c.execute("INSERT INTO services(name,description,duration,price,rating) VALUES(?,?,?,?,?)",s)
        masters=[
            (ids["Botir"],"Botir","Master Barber",4.9,6,1240,"Signature fades and classic cuts."),
            (None,"Aziza","Color & Style Expert",4.8,5,980,"Color, styling and modern looks."),
            (None,"Jamshid","Barber / Beard Artist",4.9,8,1530,"Beard design and precision work."),
            (None,"Madina","Senior Stylist",5.0,9,1870,"Elegant styling and consultations."),
        ]
        for m in masters: c.execute("INSERT INTO masters(user_id,name,specialization,rating,experience,completed_orders,bio) VALUES(?,?,?,?,?,?,?)",m)
        service_ids=[r["id"] for r in c.execute("SELECT id FROM services")]
        master_ids=[r["id"] for r in c.execute("SELECT id FROM masters")]
        appts=[
            (ids["Akmal"],master_ids[0],service_ids[1],"2026-08-17","11:00","confirmed",90000,""),
            (ids["Dilnoza"],master_ids[1],service_ids[5],"2026-08-18","15:30","pending",80000,"Birthday styling"),
            (ids["Sardor"],master_ids[2],service_ids[3],"2026-08-16","18:00","completed",120000,""),
        ]
        for a in appts: c.execute("INSERT INTO appointments(client_id,master_id,service_id,date,time,status,price,notes,created_at) VALUES(?,?,?,?,?,?,?,?,?)",(*a,now))
        msgs=[(ids["Akmal"],ids["Admin"],"Здравствуйте! Хочу уточнить детали завтрашней записи."),
              (ids["Admin"],ids["Akmal"],"Добрый день! Конечно. Запись подтверждена, ждём вас в 11:00."),
              (ids["Botir"],ids["Admin"],"Сегодня график заполнен на 80%.")]
        for m in msgs: c.execute("INSERT INTO messages(sender_id,receiver_id,body,created_at,read_at) VALUES(?,?,?,?,?)",(*m,now,None))
        c.execute("INSERT INTO requests(user_id,subject,message,status,created_at) VALUES(?,?,?,?,?)",
                  (ids["Akmal"],"Уточнение по записи","Можно ли перенести запись на 12:00?","Waiting",now))
        for uid,title,body,kind in [(ids["Akmal"],"Запись подтверждена","Завтра в 11:00 — Skin Fade.","appointment"),
                                     (ids["Akmal"],"Новая акция","Weekend — скидка 10% на Cut + Beard.","promo")]:
            c.execute("INSERT INTO notifications(user_id,title,body,kind,created_at) VALUES(?,?,?,?,?)",(uid,title,body,kind,now))
        for product,qty,mn,price,supplier in [
            ("Matte Clay",24,10,65000,"Urban Groom"),
            ("Beard Oil",7,12,85000,"Barber Supply"),
            ("Shampoo Pro",42,15,90000,"Salon Market"),
            ("Aftershave",4,10,55000,"Urban Groom"),
            ("Disposable Towels",180,50,1800,"CleanPro")]:
            status="low" if qty<mn else "ok"
            c.execute("INSERT INTO inventory(product,quantity,min_stock,price,supplier,status) VALUES(?,?,?,?,?,?)",(product,qty,mn,price,supplier,status))
        for code,title,discount,uses in [("FIRST10","First Visit",10,100),("WEEKEND15","Weekend",15,50),("BIRTHDAY20","Birthday",20,30),("FRIEND10","Bring a Friend",10,80)]:
            c.execute("INSERT INTO promocodes(code,title,discount,uses_left) VALUES(?,?,?,?)",(code,title,discount,uses))
        start=datetime.date(2026,8,10)
        for i in range(7):
            d=(start+datetime.timedelta(days=i)).isoformat()
            vals=(d,180+i*17,8+i,52+i*3,25+i*2,31+i,420000+i*65000,2+i%3,1+i%2,40+i*4,3+i)
            c.execute("INSERT INTO analytics(day,visitors,registered,active_users,messages,appointments,revenue,cancelled,no_shows,likes,dislikes) VALUES(?,?,?,?,?,?,?,?,?,?,?)",vals)
        for uid,reason,amt in [(ids["Akmal"],"Welcome bonus",100),(ids["Akmal"],"Completed service",120),(ids["Akmal"],"Review reward",30)]:
            c.execute("INSERT INTO bonuses(user_id,amount,reason,created_at) VALUES(?,?,?,?)",(uid,amt,reason,now))
        for action in ["registration","login","appointment created","message sent","settings changed"]:
            c.execute("INSERT INTO logs(user_id,action,meta,created_at) VALUES(?,?,?,?)",(ids["Akmal"],action,"seed",now))

init_db()
seed()
