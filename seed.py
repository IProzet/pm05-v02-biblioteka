from werkzeug.security import generate_password_hash
BOOKS={"Александр Пушкин":"Капитанская дочка|Дубровский|Евгений Онегин|Пиковая дама|Метель","Антон Чехов":"Вишнёвый сад|Палата № 6|Чайка|Три сестры|Дама с собачкой","Иван Тургенев":"Отцы и дети|Ася|Первая любовь|Дворянское гнездо","Лев Толстой":"Война и мир|Анна Каренина|Детство|После бала","Фёдор Достоевский":"Белые ночи|Преступление и наказание|Идиот|Братья Карамазовы","Николай Гоголь":"Мёртвые души|Шинель|Ревизор|Тарас Бульба","Михаил Булгаков":"Мастер и Маргарита|Собачье сердце|Белая гвардия","Жюль Верн":"Таинственный остров|Дети капитана Гранта|Вокруг света за восемьдесят дней|Путешествие к центру Земли","Александр Грин":"Алые паруса|Бегущая по волнам","Иван Гончаров":"Обломов|Обыкновенная история","Михаил Лермонтов":"Герой нашего времени|Мцыри","Джек Лондон":"Белый Клык|Мартин Иден|Зов предков"}
def populate(db):
    with db.tx("demo",True) as c:
        c.execute("SELECT COUNT(*) AS n FROM users")
        if c.fetchone()["n"]:return
        users=[];books=[]
        for login,role in [("admin","admin"),("operator","operator"),("reader","reader"),("reader2","reader")]:
            c.execute("INSERT INTO users(login,password_hash,role) VALUES(%s,%s,%s)",(login,generate_password_hash("Library-"+login+"-26"),role));users.append(c.lastrowid)
        for author,items in BOOKS.items():
            for title in items.split("|"):
                n=len(books)+1;c.execute("INSERT INTO books(code,title,author,copies) VALUES(%s,%s,%s,%s)",(f"Б-{n:04}",title,author,1+n%4));books.append(c.lastrowid)
        for i,(k,state) in enumerate([(0,"returned"),(0,"returned"),(6,"returned"),(0,"issued"),(7,"reserved"),(14,"issued"),(21,"reserved"),(22,"cancelled"),(5,"returned"),(30,"reserved"),(18,"returned"),(14,"reserved")]):
            c.execute("INSERT INTO reservations(user_id,book_id,status) VALUES(%s,%s,%s)",(users[2+i%2],books[k],state))
