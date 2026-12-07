import io, unittest
from contextlib import contextmanager
from unittest.mock import Mock
from pymysql.err import IntegrityError
from werkzeug.security import generate_password_hash
from openpyxl import Workbook,load_workbook
from domain import Error
from services import Library
A=dict(id=1,login="admin",role="admin");U=dict(id=3,login="reader",role="reader")
B=dict(code="A1",title="Ася",author="Иван Тургенев",copies=1)
R=dict(id=5,status="reserved",day="03.09.2026",user_id=3,login="reader",code="A1",title="Ася",author="Иван Тургенев")
class ServicesTest(unittest.TestCase):
 def setUp(self):
    self.c=Mock(lastrowid=5)
    @contextmanager
    def tx(*args,**kwargs):yield self.c
    self.db=Mock();self.db.tx=tx;self.db.version.return_value=2;self.v=Mock();self.s=Library(self.db,self.v)
 def denied(self,code,fn,*args):
    with self.assertRaises(Error) as e:fn(*args)
    self.assertEqual(e.exception.code,code)
 def test_actor_guest(self):
    self.assertIsNone(self.s.actor(None));self.c.fetchone.return_value=U;self.assertEqual(self.s.actor(3),U);self.denied(401,self.s.catalog,None)
 def test_register_limits(self):
    for login,pwd in [("abc","12345678"),("a"*64,"p"*128)]:self.assertEqual(self.s.register(login,pwd),5)
 def test_register_errors(self):
    for login,pwd in [("ab","password"),("aaa","1234567"),("a"*65,"passpass"),("aaa","p"*129)]:self.denied(400,self.s.register,login,pwd)
    self.c.execute.side_effect=IntegrityError();self.denied(409,self.s.register,"abc","passpass")
 def test_login(self):
    self.c.fetchone.return_value={"id":3,"password_hash":generate_password_hash("testpass")}
    self.assertEqual(self.s.login("reader","testpass"),3);self.denied(401,self.s.login,"reader","bad");self.c.fetchone.return_value=None;self.denied(401,self.s.login,"abc","pass")
 def test_profile(self):
    row=dict(phone="",passport="",email="");self.c.fetchone.return_value=row;self.v.decode.return_value=""
    self.assertEqual(self.s.profile(U,row),row);self.assertEqual(self.v.encode.call_count,3);self.denied(400,self.s.profile,U,{"email":"broken"})
 def test_catalog(self):
    self.c.fetchone.return_value={"n":1};self.c.fetchall.return_value=[B]
    for q in ["Тургенев","Ту",""]:
        self.assertEqual(self.s.catalog(U,q,"title",2)["rows"],[B]);self.assertEqual(self.c.execute.call_args.args[1][-1],20)
    self.db.version.return_value=1;self.assertEqual(self.s.catalog(U,"Тургенев")["total"],1)
    for page in [0,-1,"abc",100001]:self.denied(400,self.s.catalog,U,"","title",page)
    self.denied(400,self.s.catalog,U,"","bad")
 def test_book_crud(self):
    self.assertEqual(self.s.book(A,B),5);self.c.fetchone.side_effect=[{"id":5},{"n":1},{"id":5}]
    self.assertEqual(self.s.book(A,B,5),5);self.assertEqual(self.s.book(A,{},5,True),5)
 def test_book_invalid(self):
    self.denied(403,self.s.book,U,B)
    for qty in [0,1000,"half"]:self.denied(400,self.s.book,A,dict(B,copies=qty))
    self.assertEqual(self.s.book(A,dict(B,copies=999)),5);self.c.fetchone.side_effect=[None,{"id":5},{"n":2}]
    self.denied(404,self.s.book,A,B,5);self.denied(409,self.s.book,A,B,5)
    self.c.execute.side_effect=IntegrityError();self.denied(409,self.s.book,A,B)
 def test_last_copy(self):
    self.c.fetchone.return_value={"copies":1};self.c.fetchall.return_value=[];self.assertEqual(self.s.reserve(U,1),5)
    for uid in [3,4]:self.c.fetchall.return_value=[{"user_id":uid}];self.denied(409,self.s.reserve,U,1)
    self.c.fetchone.return_value=None;self.denied(404,self.s.reserve,U,1)
 def test_records(self):
    self.c.fetchall.return_value=[R];self.assertEqual(self.s.records(U,5),[R]);self.assertIn("r.user_id=%s",self.c.execute.call_args.args[0])
    self.s.records(A);self.assertNotIn(" WHERE ",self.c.execute.call_args.args[0]);self.c.fetchall.return_value=[];self.denied(404,self.s.records,U,999)
 def test_status(self):
    self.c.fetchone.return_value=dict(status="reserved",user_id=3);self.s.change(U,5,"cancelled");self.s.change(A,5,"issued")
    self.denied(403,self.s.change,U,5,"issued");self.denied(409,self.s.change,A,5,"returned")
    self.c.fetchone.return_value=dict(status="issued",user_id=4);self.denied(404,self.s.change,U,5,"cancelled");self.s.change(A,5,"returned")
 def test_staff(self):
    self.c.fetchall.side_effect=[[dict(status="issued",n=1)],[],[],[],[U],[U]]
    self.assertEqual(self.s.analytics(A)["counts"]["issued"],1);self.s.journal(A,"audit");self.s.journal(A,"errors")
    self.assertEqual(self.s.accounts(A),[U]);self.s.accounts(A,3,"operator");self.denied(400,self.s.accounts,A,1,"reader");self.denied(403,self.s.journal,U,"audit")
 def test_import_mixed(self):
    raw="code;title;author;copies\nA;Ася;Тургенев;1\nB;Книга;Автор;0\na;b\n".encode();p=Mock()
    self.assertEqual(self.s.ingest(A,"b.csv",raw,p),dict(added=1,errors=2));self.assertEqual(p.call_count,3)
 def test_excel_errors(self):
    w=Workbook();w.active.append(["code","title","author","copies"]);w.active.append(["I","Книга","Автор",2]);out=io.BytesIO();w.save(out)
    self.assertEqual(self.s.ingest(A,"a.xlsx",out.getvalue(),lambda _:None)["added"],1)
    for n,r in [("a.xlsx",b"bad"),("a.csv",b"bad"),("a.xml",b""),("a.csv",b"x"*2000001)]:self.denied(400,self.s.ingest,A,n,r,lambda _:None)
 def test_export(self):
    self.c.fetchall.return_value=[dict(R,title="=1+1")];self.assertIn("'=1+1",self.s.export(A,"csv").decode("utf-8-sig"))
    self.assertEqual(load_workbook(io.BytesIO(self.s.export(A,"xlsx"))).active["F2"].value,"Забронировано");self.denied(403,self.s.export,U,"csv");self.denied(400,self.s.export,A,"other")
if __name__=="__main__":unittest.main()
