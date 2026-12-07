"""Прикладной слой. БД и шифратор передаются в конструктор."""
import csv, io, re
from pathlib import Path
from openpyxl import Workbook,load_workbook
from pymysql.err import IntegrityError
from werkzeug.security import generate_password_hash,check_password_hash
from domain import allow,Error,RIGHTS,FLOW,STATES,book_data,contact_data,text

ACTIVE="('reserved','issued')"
RECORDS="""SELECT r.id,r.status,DATE_FORMAT(r.created_at,'%%d.%%m.%%Y') AS day,r.user_id,u.login,b.code,b.title,b.author
FROM reservations r JOIN users u ON u.id=r.user_id JOIN books b ON b.id=r.book_id"""
class Library:
    def __init__(self,db,vault):self.db,self.vault=db,vault
    def actor(self,uid):
        if not uid:return None
        with self.db.tx() as c:
            c.execute("SELECT id,login,role FROM users WHERE id=%s",(uid,));return c.fetchone()
    def register(self,login,password):
        if not re.fullmatch(r"[\w.-]{3,64}",str(login or "")):raise Error("Логин должен содержать от 3 до 64 символов")
        if not isinstance(password,str) or not 8<=len(password)<=128:raise Error("Укажите пароль длиной от 8 до 128 символов")
        with self.db.tx(login,True) as c:
            try:c.execute("INSERT INTO users(login,password_hash,role) VALUES(%s,%s,'reader')",(login,generate_password_hash(password)))
            except IntegrityError:raise Error("Логин уже занят",409)
            return c.lastrowid
    def login(self,login,password):
        with self.db.tx() as c:
            c.execute("SELECT id,password_hash FROM users WHERE login=%s",(text(login,"Логин",64),));u=c.fetchone()
        if not u or not check_password_hash(u["password_hash"],str(password or "")[:129]):raise Error("Неверный логин или пароль",401)
        return u["id"]
    def catalog(self,a,q="",sort="title",page=1):
        allow(a,"catalog")
        try:page=int(page)
        except (ValueError,TypeError):raise Error("Неверная страница")
        if not 1<=page<=100000:raise Error("Неверная страница")
        order={"title":"b.title,b.id","author":"b.author,b.title,b.id","new":"b.id DESC"}.get(sort)
        if not order or len(q)>100:raise Error("Проверьте параметры поиска")
        with self.db.tx() as c:
            where="";args=()
            if q.strip():
                tokens=re.findall(r"[^\W_]+",q)
                if self.db.version(c)>=2 and tokens and all(len(t)>=3 for t in tokens):
                    where=" WHERE MATCH(b.title,b.author) AGAINST (%s IN BOOLEAN MODE)";args=(" ".join("+"+t+"*" for t in tokens),)
                else:
                    where=" WHERE LOCATE(%s,b.title)>0 OR LOCATE(%s,b.author)>0";args=(q,q)
            c.execute("SELECT COUNT(*) AS n FROM books b"+where,args);total=c.fetchone()["n"]
            c.execute(f"SELECT b.*,b.copies-(SELECT COUNT(*) FROM reservations r WHERE r.book_id=b.id AND r.status IN {ACTIVE}) AS available FROM books b"+where+" ORDER BY "+order+" LIMIT 20 OFFSET %s",args+((page-1)*20,))
            return dict(rows=c.fetchall(),total=total,page=page)
    def book(self,a,d,bid=None,remove=False):
        allow(a,"manage")
        with self.db.tx(a["login"],True) as c:
            if bid is not None:
                c.execute("SELECT id FROM books WHERE id=%s FOR UPDATE",(bid,))
                if not c.fetchone():raise Error("Книга не найдена",404)
            try:
                if remove:c.execute("DELETE FROM books WHERE id=%s",(bid,));return bid
                values=book_data(d)
                if bid is None:
                    c.execute("INSERT INTO books(code,title,author,copies) VALUES(%s,%s,%s,%s)",values);return c.lastrowid
                c.execute(f"SELECT COUNT(*) AS n FROM reservations WHERE book_id=%s AND status IN {ACTIVE}",(bid,))
                if c.fetchone()["n"]>values[-1]:raise Error("Часть экземпляров занята",409)
                c.execute("UPDATE books SET code=%s,title=%s,author=%s,copies=%s WHERE id=%s",values+(bid,));return bid
            except IntegrityError:raise Error("Код уже используется или есть история бронирования",409)
    def reserve(self,a,bid):
        allow(a,"reserve")
        with self.db.tx(a["login"],True) as c:
            c.execute("SELECT copies FROM books WHERE id=%s FOR UPDATE",(bid,));b=c.fetchone()
            if not b:raise Error("Книга не найдена",404)
            c.execute(f"SELECT user_id FROM reservations WHERE book_id=%s AND status IN {ACTIVE} FOR UPDATE",(bid,));rows=c.fetchall()
            if any(r["user_id"]==a["id"] for r in rows):raise Error("У вас уже есть бронь",409)
            if len(rows)>=b["copies"]:raise Error("Свободных экземпляров нет",409)
            c.execute("INSERT INTO reservations(user_id,book_id) VALUES(%s,%s)",(a["id"],bid));return c.lastrowid
    def records(self,a,rid=None):
        allow(a,"own" if rid is None else "ticket");clauses=[];args=[]
        if "issue" not in RIGHTS[a["role"]]:clauses.append("r.user_id=%s");args.append(a["id"])
        if rid is not None:clauses.append("r.id=%s");args.append(rid)
        with self.db.tx() as c:
            c.execute(RECORDS+(" WHERE "+" AND ".join(clauses) if clauses else "")+" ORDER BY r.id DESC",tuple(args));rows=c.fetchall()
        if rid is not None and not rows:raise Error("Бронь не найдена",404)
        return rows
    def change(self,a,rid,status):
        allow(a,"own" if status=="cancelled" else "issue")
        with self.db.tx(a["login"],True) as c:
            c.execute("SELECT user_id,status FROM reservations WHERE id=%s FOR UPDATE",(rid,));r=c.fetchone()
            if not r or ("issue" not in RIGHTS[a["role"]] and r["user_id"]!=a["id"]):raise Error("Бронь не найдена",404)
            if status not in FLOW.get(r["status"],set()):raise Error("Недопустимый переход",409)
            c.execute("UPDATE reservations SET status=%s WHERE id=%s",(status,rid))
    def profile(self,a,d=None):
        allow(a,"profile")
        with self.db.tx(a["login"],d is not None) as c:
            if d is not None:
                clean=contact_data(d);values=[self.vault.encode(clean[k],f"{a['id']}/{k}") for k in ("phone","passport","email")]
                c.execute("UPDATE users SET phone=%s,passport=%s,email=%s WHERE id=%s",(*values,a["id"]))
            c.execute("SELECT phone,passport,email FROM users WHERE id=%s",(a["id"],));return {k:self.vault.decode(v,f"{a['id']}/{k}") for k,v in c.fetchone().items()}
    def analytics(self,a):
        allow(a,"analytics")
        with self.db.tx() as c:
            c.execute("SELECT status,COUNT(*) AS n FROM reservations GROUP BY status");counts={r["status"]:r["n"] for r in c.fetchall()}
            c.execute("SELECT b.title,COUNT(*) AS n FROM reservations r JOIN books b ON b.id=r.book_id GROUP BY b.id,b.title ORDER BY n DESC,b.title LIMIT 5")
            return dict(counts={k:counts.get(k,0) for k in STATES},top=c.fetchall())
    def journal(self,a,kind):
        options={"audit":("audit","audit"),"errors":("import","import_errors")}
        right,table=options[kind];allow(a,right)
        with self.db.tx() as c:c.execute("SELECT * FROM "+table+" ORDER BY id DESC LIMIT 100");return c.fetchall()
    def accounts(self,a,uid=None,role=None):
        allow(a,"roles")
        with self.db.tx(a["login"],uid is not None) as c:
            if uid is not None:
                if uid==a["id"] or role not in RIGHTS:raise Error("Проверьте роль и пользователя")
                c.execute("UPDATE users SET role=%s WHERE id=%s",(role,uid))
            c.execute("SELECT id,login,role FROM users ORDER BY id");return c.fetchall()
    def ingest(self,a,name,raw,progress):
        allow(a,"import")
        if len(raw)>2_000_000:raise Error("Файл больше 2 МБ")
        try:
            if name.lower().endswith(".csv"):rows=list(csv.reader(io.StringIO(raw.decode("utf-8-sig")),delimiter=";"))
            elif name.lower().endswith(".xlsx"):
                wb=load_workbook(io.BytesIO(raw),read_only=True,data_only=True)
                try:rows=list(wb.active.values)
                finally:wb.close()
            else:raise Error("Выберите CSV или XLSX")
        except Error:raise
        except Exception as e:raise Error("Не удалось прочитать файл") from e
        keys=["code","title","author","copies"]
        if not rows or list(rows[0])!=keys or len(rows)>5001:raise Error("Нужны столбцы code;title;author;copies и до 5000 строк")
        ok=bad=0
        with self.db.tx(a["login"],True) as c:
            for i,values in enumerate(rows[1:],2):
                try:
                    if len(values)!=4:raise Error("Ожидается 4 поля")
                    c.execute("INSERT INTO books(code,title,author,copies) VALUES(%s,%s,%s,%s)",book_data(dict(zip(keys,values))));ok+=1
                except (Error,IntegrityError) as e:
                    c.execute("INSERT INTO import_errors(filename,line_no,reason) VALUES(%s,%s,%s)",(Path(name).name[:160],i,str(e) if isinstance(e,Error) else "Код уже существует"));bad+=1
                progress(int((i-1)*95/max(1,len(rows)-1)))
        return dict(added=ok,errors=bad)
    def export(self,a,fmt):
        allow(a,"export")
        if fmt not in ("csv","xlsx"):raise Error("Неизвестный формат")
        rows=[["№","Читатель","Код","Книга","Дата","Статус"]]
        for r in self.records(a):
            values=[r["id"],r["login"],r["code"],r["title"],r["day"],STATES[r["status"]]]
            rows.append([("'"+v if isinstance(v,str) and v.startswith(("=","+","-","@","\t","\r")) else v) for v in values])
        if fmt=="csv":
            out=io.StringIO();csv.writer(out,delimiter=";").writerows(rows);return out.getvalue().encode("utf-8-sig")
        wb=Workbook();ws=wb.active;ws.title="Бронирования"
        for row in rows:ws.append(row)
        ws.freeze_panes="A2";ws.auto_filter.ref=ws.dimensions
        for k,w in zip("ABCDEF",[12,20,16,50,16,20]):ws.column_dimensions[k].width=w
        out=io.BytesIO();wb.save(out);return out.getvalue()
