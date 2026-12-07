import argparse,gzip,io,os,secrets,threading,uuid,webbrowser
from concurrent.futures import ThreadPoolExecutor
from xml.sax.saxutils import escape
from flask import Flask,request,session,jsonify,render_template,send_file
from flask_caching import Cache
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from werkzeug.exceptions import HTTPException
from config import components,configure,ROOT
from domain import allow,RIGHTS,STATES,Error
from services import Library

def create_app(db,vault,secret,optimized=True):
    app=Flask(__name__);app.config.update(SECRET_KEY=secret,MAX_CONTENT_LENGTH=2100000,SESSION_COOKIE_SAMESITE="Strict",SESSION_COOKIE_HTTPONLY=True,SEND_FILE_MAX_AGE_DEFAULT=3600 if optimized else 0)
    lib=Library(db,vault);cache=Cache(app,config={"CACHE_TYPE":"SimpleCache","CACHE_DEFAULT_TIMEOUT":60})
    pool=ThreadPoolExecutor(2);jobs={};lock=threading.Lock()
    def who():return lib.actor(session.get("uid"))
    def require(k):
        a=who();allow(a,k);return a
    def body():return request.get_json(silent=True) or {}
    @app.before_request
    def check():
        if request.method not in ("GET","HEAD","OPTIONS"):
            token=session.get("csrf","")
            if not token or not secrets.compare_digest(token,request.headers.get("X-CSRF-Token","")):raise Error("Обновите страницу",403)
    @app.after_request
    def headers(r):
        r.headers["X-Content-Type-Options"]="nosniff"
        if not request.path.startswith("/static/"):r.headers["Cache-Control"]="private, no-store"
        if optimized and "gzip" in request.headers.get("Accept-Encoding","") and not r.direct_passthrough and r.mimetype in ("text/html","application/json") and len(r.get_data())>1024:
            r.set_data(gzip.compress(r.get_data()));r.headers["Content-Encoding"]="gzip";r.vary.add("Accept-Encoding")
        return r
    @app.errorhandler(Error)
    def err(e):return jsonify(error=str(e)),e.code
    @app.errorhandler(HTTPException)
    def err_http(e):return jsonify(error=e.description),e.code
    @app.get("/")
    def index():
        session.setdefault("csrf",secrets.token_urlsafe(32));a=who();tab=request.args.get("tab","catalog")
        data=None;permissions=RIGHTS[a["role"]] if a else set()
        if a:
            if tab=="catalog":allow(a,"catalog")
            elif tab=="records":data=lib.records(a)
            elif tab=="analytics":data=lib.analytics(a)
            elif tab in ("audit","errors"):data=lib.journal(a,tab)
            elif tab=="profile":data=lib.profile(a)
            elif tab=="admin":
                allow(a,"backup")
                with db.tx() as c:version=db.version(c)
                data=dict(version=version,backups=sorted([p.name for p in db.backups.glob("*.bak")],reverse=True),accounts=lib.accounts(a))
            else:raise Error("Раздел не найден",404)
        return render_template("index.html",a=a,tab=tab,data=data,rights=permissions,states=STATES,csrf=session["csrf"],opt=optimized)
    @app.post("/api/login")
    @app.post("/api/register")
    def auth():
        d=body();fn=lib.login if request.path.endswith("login") else lib.register
        uid=fn(d.get("login"),d.get("password"));session.clear();session.update(uid=uid,csrf=secrets.token_urlsafe(32));return jsonify(ok=True)
    @app.post("/api/logout")
    def logout():require("own");session.clear();return jsonify(ok=True)
    @app.get("/api/catalog")
    def catalog():
        a=require("catalog");args=(request.args.get("q",""),request.args.get("sort","title"),request.args.get("page","1"));key=repr(args)
        result=cache.get(key) if optimized else None
        if result is None:
            result=lib.catalog(a,*args)
            if optimized:cache.set(key,result)
        return jsonify(result)
    @app.post("/api/books")
    @app.route("/api/books/<int:bid>",methods=["PATCH","DELETE"])
    def book(bid=None):
        value=lib.book(who(),body(),bid,request.method=="DELETE");cache.clear();return jsonify(id=value)
    @app.route("/api/reservations",methods=["GET","POST"])
    def reservations():
        a=who()
        if request.method=="GET":return jsonify(lib.records(a))
        rid=lib.reserve(a,body().get("book_id"));cache.clear();return jsonify(id=rid),201
    @app.patch("/api/reservations/<int:rid>")
    def status(rid):
        lib.change(who(),rid,body().get("status"));cache.clear();return jsonify(ok=True)
    @app.route("/api/profile",methods=["GET","PATCH"])
    def profile():return jsonify(lib.profile(who(),body() if request.method=="PATCH" else None))
    @app.get("/api/analytics")
    def analytics():return jsonify(lib.analytics(who()))
    @app.get("/api/audit")
    def audit():return jsonify(lib.journal(who(),"audit"))
    @app.get("/api/import/errors")
    def errors():return jsonify(lib.journal(who(),"errors"))
    @app.patch("/api/accounts/<int:uid>")
    def role(uid):return jsonify(lib.accounts(who(),uid,body().get("role")))
    @app.post("/api/schema")
    def schema():
        a=require("schema");v=db.migrate(body().get("version"),a["login"]);cache.clear();return jsonify(version=v)
    @app.get("/api/export/<fmt>")
    def export(fmt):
        return send_file(io.BytesIO(lib.export(who(),fmt)),download_name="reservations."+fmt,as_attachment=True,mimetype="text/csv" if fmt=="csv" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    @app.get("/ticket/<int:rid>")
    def ticket(rid):
        r=lib.records(who(),rid)[0];r["label"]=STATES[r["status"]]
        fields=[("Читатель",r["login"]),("Книга",r["title"]),("Автор",r["author"]),("Код книги",r["code"]),("Дата",r["day"]),("Статус",r["label"])]
        if request.args.get("format")!="pdf":return render_template("ticket.html",rid=rid,fields=fields)
        buf=io.BytesIO();pdfmetrics.registerFont(TTFont("BookSans",str(ROOT/"static"/"DejaVuSans.ttf")))
        doc=SimpleDocTemplate(buf,pagesize=(148*mm,210*mm),leftMargin=16*mm,rightMargin=16*mm)
        style=ParagraphStyle("text",fontName="BookSans",fontSize=12,leading=19)
        h=ParagraphStyle("title",fontName="BookSans",fontSize=21,leading=28)
        parts=[Paragraph("Библиотека",style),Spacer(1,8*mm),Paragraph(f"Талон бронирования № {rid}",h),Spacer(1,10*mm)]+[Paragraph(k+" — "+escape(str(v)),style) for k,v in fields]
        doc.build(parts);buf.seek(0);return send_file(buf,mimetype="application/pdf",as_attachment=True,download_name=f"ticket-{rid}.pdf")
    @app.post("/api/jobs/<kind>")
    def start(kind):
        if kind not in ("import","backup","restore"):raise Error("Неизвестная задача")
        a=require(kind);name=body().get("name");raw=None
        if kind=="import":
            f=request.files.get("file")
            if not f:raise Error("Выберите файл")
            name,raw=f.filename,f.read()
        key=uuid.uuid4().hex
        with lock:
            done=[k for k,v in jobs.items() if v["state"]!="running"]
            for k in done[:-40]:del jobs[k]
            jobs[key]=dict(owner=a["id"],state="running",progress=0)
        def upd(**d):
            with lock:jobs[key].update(d)
        def work():
            try:
                current=lib.actor(a["id"]);allow(current,kind)
                progress=lambda n:upd(progress=n)
                if kind=="import":v=lib.ingest(current,name,raw,progress)
                elif kind=="backup":v=db.backup(progress)
                else:v=db.restore(name,progress)
                cache.clear();upd(state="done",progress=100,result=v)
            except Exception as e:
                app.logger.exception("Ошибка фоновой задачи");upd(state="error",error=str(e) if isinstance(e,Error) else "Ошибка операции. См. журнал сервера.")
        pool.submit(work);return jsonify(job=key),202
    @app.get("/api/jobs/status/<key>")
    def job(key):
        with lock:
            j=jobs.get(key)
            if not j or j["owner"]!=session.get("uid"):raise Error("Задача не найдена",404)
            return jsonify(j)
    return app
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("command",choices=["setup","run","backup"],nargs="?",default="run");p.add_argument("--browser",action="store_true");args=p.parse_args()
    if args.command=="setup":configure()
    db,vault,secret=components()
    if args.command=="setup":
        from seed import populate
        db.init();db.migrate(2,"setup");populate(db);print("Установка завершена.")
    elif args.command=="backup":print(db.backup(lambda _:None))
    else:
        from waitress import serve
        port=int(os.environ.get("PM05_PORT","5050"))
        if args.browser:threading.Timer(1,lambda:webbrowser.open(f"http://127.0.0.1:{port}")).start()
        print(f"http://127.0.0.1:{port}",flush=True);serve(create_app(db,vault,secret,os.environ.get("PM05_BASELINE")!="1"),host="127.0.0.1",port=port)
