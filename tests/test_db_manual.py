"""Сквозная проверка в новой временной БД. Запуск: python -m tests.test_db_manual"""
import os,uuid,tempfile,time,json,io
from pathlib import Path
from statistics import median
from concurrent.futures import ThreadPoolExecutor
import pymysql
from openpyxl import load_workbook
from config import components
from data import Database,Vault
from services import Library
from domain import Error
from app import create_app
from seed import populate
def run():
 params=components()[0].settings.copy();params.pop("database")
 if os.getenv("PM05_TEST_ADMIN"):params.update(user=os.environ["PM05_TEST_ADMIN"],password=os.getenv("PM05_TEST_PASSWORD",""))
 sql=pymysql.connect(**params,autocommit=True);name="pm05_check_"+uuid.uuid4().hex[:12]
 with sql.cursor() as c:c.execute(f"CREATE DATABASE {name} CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
 try:
  with tempfile.TemporaryDirectory() as tmp:
   vault=Vault(os.urandom(32));db=Database(dict(**params,database=name),tmp,vault);db.init();db.migrate(2,"test");populate(db)
   lib=Library(db,vault);app=create_app(db,vault,"isolated-test");a=app.test_client();r=app.test_client()
   def token(client):
    with client.session_transaction() as s:return {"X-CSRF-Token":s["csrf"]}
   def login(client,user):
    client.get("/");assert client.post("/api/login",json=dict(login=user,password="Library-"+user+"-26"),headers=token(client)).status_code==200;return token(client)
   ah=login(a,"admin");rh=login(r,"reader");new=app.test_client();new.get("/")
   assert new.post("/api/register",json=dict(login="student",password="testpass123"),headers=token(new)).status_code==200
   assert r.get("/api/audit").status_code==403 and r.get("/ticket/12").status_code==404
   print("Регистрация, вход, запрет аудита читателю и защита чужого талона: OK")
   profile=dict(phone="+70000000000",email="demo@example.test",passport="0000 000000")
   assert r.patch("/api/profile",json=profile,headers=rh).json==profile
   with db.tx() as c:
    c.execute("SELECT phone,passport,email FROM users WHERE id=3");raw=c.fetchone();assert all(v not in raw[k] for k,v in profile.items())
   print("AES-GCM: три поля защищены в БД, чтение через профиль корректно.")
   book=dict(code="TEMP",title="Тестовая книга",author="Тест",copies=1)
   bid=a.post("/api/books",json=book,headers=ah).json["id"]
   def attempt(uid):
    try:return lib.reserve(lib.actor(uid),bid)
    except Error as e:assert e.code==409;return None
   with ThreadPoolExecutor(2) as pool:wins=list(pool.map(attempt,[3,4]))
   assert sum(v is not None for v in wins)==1;rid=next(v for v in wins if v)
   for state in ("issued","returned"):assert a.patch(f"/api/reservations/{rid}",json={"status":state},headers=ah).status_code==200
   assert a.get(f"/ticket/{rid}?format=pdf").data.startswith(b"%PDF")
   assert a.get("/api/export/csv").data.startswith(b"\xef\xbb\xbf") and load_workbook(io.BytesIO(a.get("/api/export/xlsx").data)).active.max_row==14
   print("Две одновременные брони последнего экземпляра: одна принята, одна отклонена. Выдача, возврат, PDF, CSV, Excel: OK")
   def job(res):
    assert res.status_code==202
    for _ in range(300):
     j=a.get("/api/jobs/status/"+res.json["job"]).json
     if j["state"]!="running":assert j["state"]=="done",j;return j["result"]
     time.sleep(.02)
    raise AssertionError("Таймаут")
   example="code;title;author;copies\nOK;Заголовок;Автор;1\nERR;Без запаса;Автор;0\n".encode()
   assert job(a.post("/api/jobs/import",data={"file":(io.BytesIO(example),"example.csv")},headers=ah))=={"added":1,"errors":1}
   assert a.get("/api/import/errors").json[0]["line_no"]==3
   print("Фоновый импорт: принята 1 строка, отклонена 1 строка, ошибка записана для строки 3.")
   bk=job(a.post("/api/jobs/backup",json={},headers=ah));extra=dict(book,code="DEL");eid=a.post("/api/books",json=extra,headers=ah).json["id"]
   a.patch(f"/api/books/{eid}",json=dict(extra,title="Изменено"),headers=ah);a.delete(f"/api/books/{eid}",headers=ah)
   assert {x["action"] for x in a.get("/api/audit").json if x["entity"]=="books" and x["record_id"]==eid}=={"INSERT","UPDATE","DELETE"}
   a.post("/api/books",json=dict(book,code="AFTERBACKUP"),headers=ah);job(a.post("/api/jobs/restore",json={"name":bk},headers=ah))
   with db.tx() as c:
    c.execute("SELECT COUNT(*) AS n FROM books WHERE code='AFTERBACKUP'");assert not c.fetchone()["n"]
   assert r.get("/api/profile").json==profile
   print("Триггеры I/U/D и восстановление точного набора книг и защищённого профиля: OK")
   results={}
   for v in (1,2):
    assert a.post("/api/schema",json={"version":v},headers=ah).json["version"]==v
    stmt="SELECT id FROM books WHERE LOCATE(%s,title)>0 OR LOCATE(%s,author)>0" if v==1 else "SELECT id FROM books WHERE MATCH(title,author) AGAINST (%s IN BOOLEAN MODE)"
    args=("Пушкин","Пушкин") if v==1 else ("+Пушкин*",)
    with db.tx() as c:
     c.execute("EXPLAIN "+stmt,args);plan=c.fetchone();samples=[]
     for _ in range(31):
      t=time.perf_counter_ns();c.execute(stmt,args);hits=c.fetchall();samples.append((time.perf_counter_ns()-t)/1000000)
    assert len(hits)==5
    results[str(v)]=dict(type=plan["type"],key=plan["key"],rows=plan["rows"],ms=round(median(samples[1:]),3),hits=len(hits))
   print("Миграции v2 → v1 → v2 и поиск после отката: OK");print(json.dumps(results,ensure_ascii=False))
 finally:
  with sql.cursor() as c:c.execute(f"DROP DATABASE {name}")
  sql.close()
if __name__=="__main__":run()
