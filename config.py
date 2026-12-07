import os,base64,json,secrets,getpass
from pathlib import Path
import pymysql
from data import Database,Vault
ROOT=Path(__file__).resolve().parent
HOME=Path(os.environ.get("PM05_DATA",Path.home()/".pm05-library"))
def write_config(settings):
    HOME.mkdir(exist_ok=True,parents=True)
    with (HOME/"config.json").open("x",encoding="utf-8") as f:json.dump(dict(mysql=settings,key=base64.b64encode(os.urandom(32)).decode(),secret=secrets.token_hex(32)),f)
    (HOME/"config.json").chmod(0o600)
def configure():
    if (HOME/"config.json").exists():return
    host=input("Адрес MySQL [127.0.0.1]: ").strip() or "127.0.0.1"
    port=int(input("Порт [3306]: ").strip() or "3306")
    admin=input("Администратор MySQL [root]: ").strip() or "root"
    pwd=getpass.getpass("Пароль администратора MySQL: ");user="pm05_"+secrets.token_hex(4);new=secrets.token_urlsafe(27)
    conn=pymysql.connect(host=host,port=port,user=admin,password=pwd,autocommit=True)
    try:
        with conn.cursor() as c:
            c.execute("CREATE DATABASE pm05_library CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
            c.execute("CREATE USER %s@'%%' IDENTIFIED BY %s",(user,new));c.execute("GRANT ALL ON pm05_library.* TO %s@'%%'",(user,))
    finally:conn.close()
    write_config(dict(host=host,port=port,user=user,password=new,database="pm05_library"))
def components():
    conf=json.loads((HOME/"config.json").read_text(encoding="utf-8"));v=Vault(base64.b64decode(conf["key"]));return Database(conf["mysql"],HOME,v),v,conf["secret"]
