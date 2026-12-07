import base64, json, os, uuid
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime
import pymysql
from pymysql.cursors import DictCursor
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from domain import Error

DDL = [
"CREATE TABLE IF NOT EXISTS users(id INT PRIMARY KEY AUTO_INCREMENT,login VARCHAR(64) UNIQUE NOT NULL, password_hash VARCHAR(255) NOT NULL,role ENUM('reader','operator','admin') NOT NULL,phone TEXT,passport TEXT,email TEXT) ENGINE=InnoDB",
"CREATE TABLE IF NOT EXISTS books(id INT PRIMARY KEY AUTO_INCREMENT,code VARCHAR(24) UNIQUE NOT NULL,title VARCHAR(160) NOT NULL,author VARCHAR(100) NOT NULL,copies INT NOT NULL,CHECK(copies BETWEEN 1 AND 999)) ENGINE=InnoDB",
"CREATE TABLE IF NOT EXISTS reservations(id INT PRIMARY KEY AUTO_INCREMENT,user_id INT NOT NULL,book_id INT NOT NULL,status ENUM('reserved','issued','returned','cancelled') DEFAULT 'reserved' NOT NULL,created_at DATETIME DEFAULT CURRENT_TIMESTAMP,FOREIGN KEY(user_id) REFERENCES users(id), FOREIGN KEY(book_id) REFERENCES books(id),INDEX ix_book_status(book_id,status),INDEX ix_reader(user_id,created_at)) ENGINE=InnoDB",
"CREATE TABLE IF NOT EXISTS audit(id BIGINT PRIMARY KEY AUTO_INCREMENT, stamp DATETIME DEFAULT CURRENT_TIMESTAMP,actor VARCHAR(64),entity VARCHAR(32),action VARCHAR(10),record_id INT, old_value TEXT,new_value TEXT) ENGINE=InnoDB",
"CREATE TABLE IF NOT EXISTS import_errors(id INT PRIMARY KEY AUTO_INCREMENT,stamp DATETIME DEFAULT CURRENT_TIMESTAMP,filename VARCHAR(160),line_no INT,reason VARCHAR(255)) ENGINE=InnoDB",
"CREATE TABLE IF NOT EXISTS schema_version(id INT PRIMARY KEY,version INT NOT NULL) ENGINE=InnoDB"]
TABLES={"users":"id login password_hash role phone passport email","books":"id code title author copies","reservations":"id user_id book_id status created_at","audit":"id stamp actor entity action record_id old_value new_value","import_errors":"id stamp filename line_no reason"}
class Vault:
    def __init__(self,key): self.cipher=AESGCM(key)
    def seal(self,raw,context):
        nonce=os.urandom(12)
        return nonce+self.cipher.encrypt(nonce,raw,context.encode())
    def open(self,raw,context):return self.cipher.decrypt(raw[:12],raw[12:],context.encode())
    def encode(self,v,context):return base64.b64encode(self.seal(v.encode(),context)).decode() if v else None
    def decode(self,v,context):return self.open(base64.b64decode(v),context).decode() if v else ""
class Database:
    def __init__(self,settings,folder,vault):
        self.settings,self.vault=settings,vault
        self.backups=Path(folder)/"backups";self.backups.mkdir(parents=True,exist_ok=True)
    @contextmanager
    def tx(self,actor="system",write=False):
        db=pymysql.connect(**self.settings,charset="utf8mb4",cursorclass=DictCursor)
        try:
            with db.cursor() as c:
                if write:
                    c.execute("SELECT GET_LOCK(%s,30) AS ok",("pm05_"+self.settings["database"],))
                    if c.fetchone()["ok"]!=1: raise Error("База занята",409)
                c.execute("SET @actor=%s",(actor,));yield c
            db.commit()
        except BaseException:
            db.rollback();raise
        finally:db.close()
    def init(self):
        with self.tx(write=True) as c:
            for stmt in DDL:c.execute(stmt)
            for table,cols in {"users":"login role","books":"code title author copies","reservations":"user_id book_id status"}.items():
                def snapshot(ref):
                    fields=[f"'{k}',{ref}.{k}" for k in cols.split()]
                    if table=="users":fields.extend(f"'{k}_digest',SHA2({ref}.{k},256)" for k in ("phone","passport","email"))
                    return "JSON_OBJECT("+",".join(fields)+")"
                for event in ("INSERT","UPDATE","DELETE"):
                    name=f"tr_{table}_{event.lower()}"
                    c.execute("SELECT trigger_name FROM information_schema.triggers WHERE trigger_schema=DATABASE() AND trigger_name=%s",(name,))
                    if c.fetchone():continue
                    old="NULL" if event=="INSERT" else snapshot("OLD")
                    new="NULL" if event=="DELETE" else snapshot("NEW")
                    ref="OLD" if event=="DELETE" else "NEW"
                    c.execute(f"""CREATE TRIGGER {name} AFTER {event} ON {table} FOR EACH ROW BEGIN IF COALESCE(@restoring,0)=0 THEN
                    INSERT INTO audit(actor,entity,action,record_id,old_value,new_value) VALUES(COALESCE(@actor,'sql'),'{table}','{event}',{ref}.id,{old},{new}); END IF; END""")
            c.execute("INSERT IGNORE INTO schema_version VALUES(1,1)")
    def version(self,c):
        c.execute("SELECT version FROM schema_version WHERE id=1");return c.fetchone()["version"]
    def migrate(self,version,actor):
        if version not in (1,2):raise Error("Неизвестная версия")
        with self.tx(actor,True) as c:
            c.execute("SHOW INDEX FROM books WHERE Key_name='ft_books'");indexed=bool(c.fetchall())
            if version==2 and not indexed:c.execute("ALTER TABLE books ADD FULLTEXT INDEX ft_books(title,author), ALGORITHM=COPY")
            if version==1 and indexed:c.execute("DROP INDEX ft_books ON books")
            c.execute("UPDATE schema_version SET version=%s WHERE id=1",(version,))
        return version
    def backup(self,progress):
        with self.tx(write=True) as c:
            c.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT")
            data={"version":self.version(c)}
            for i,(table,cols) in enumerate(TABLES.items(),1):
                c.execute(f"SELECT {','.join(cols.split())} FROM {table} ORDER BY id");data[table]=c.fetchall();progress(i*16)
        name=datetime.now().strftime("%Y%m%d-%H%M%S-")+uuid.uuid4().hex[:8]+".bak"
        path=self.backups/(name+".tmp");path.write_bytes(self.vault.seal(json.dumps(data,ensure_ascii=False,default=str).encode(),"snapshot"));path.replace(self.backups/name)
        return name
    def restore(self,name,progress):
        if name not in [f.name for f in self.backups.glob("*.bak")]:raise Error("Копия не найдена",404)
        try:data=json.loads(self.vault.open((self.backups/name).read_bytes(),"snapshot"))
        except Exception as exc:raise Error("Не удалось проверить целостность копии") from exc
        with self.tx("restore",True) as c:
            if data["version"]!=self.version(c):raise Error("Установите версию схемы из копии")
            c.execute("SET @restoring=1")
            for t in reversed(TABLES):c.execute("DELETE FROM "+t)
            for i,(t,cols) in enumerate(TABLES.items(),1):
                fields=cols.split();rows=[tuple(row[k] for k in fields) for row in data[t]]
                if rows:c.executemany(f"INSERT INTO {t} ({','.join(fields)}) VALUES ({','.join(['%s']*len(fields))})",rows)
                progress(i*17)
        return name
