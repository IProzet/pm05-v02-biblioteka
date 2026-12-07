import re

class Error(Exception):
    def __init__(self, message, code=400):
        super().__init__(message)
        self.code = code

READER = set("catalog reserve own profile ticket".split())
STAFF = READER | set("manage issue export analytics import".split())
RIGHTS = {"reader": READER, "operator": STAFF, "admin": STAFF | set("audit backup restore schema roles".split())}
STATES = {"reserved":"Забронировано", "issued":"Выдано", "returned":"Возвращено", "cancelled":"Отменено"}
FLOW = {"reserved":{"issued","cancelled"}, "issued":{"returned"}}
def allow(actor, permission):
    if not actor: raise Error("Войдите в систему",401)
    if permission not in RIGHTS.get(actor["role"],set()): raise Error("Недостаточно прав",403)
def text(value,name,limit):
    value=str(value or "").strip()
    if not 1<=len(value)<=limit: raise Error("Проверьте поле «"+name+"»")
    return value
def book_data(d):
    code=text(d.get("code"),"Код",24)
    if not re.fullmatch(r"[\w-]+",code): raise Error("Недопустимый код")
    title=text(d.get("title"),"Название",160)
    author=text(d.get("author"),"Автор",100)
    try: copies=int(str(d.get("copies","")))
    except ValueError: raise Error("Количество должно быть целым")
    if not 1<=copies<=999: raise Error("Укажите от 1 до 999 экземпляров")
    return code,title,author,copies
def contact_data(d):
    result={}
    for k,pattern in [("phone",r"\+?[0-9 ()-]{7,24}"),("passport",r"[0-9]{4} ?[0-9]{6}"),("email",r"[^\s@]+@[^\s@]+\.[^\s@]+")]:
        v=str(d.get(k) or "").strip()
        if len(v)>160 or (v and not re.fullmatch(pattern,v)): raise Error("Проверьте поле "+k)
        result[k]=v
    return result
