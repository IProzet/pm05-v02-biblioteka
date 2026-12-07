"use strict";
document.addEventListener("DOMContentLoaded",()=>{
 const $=id=>document.getElementById(id), msg=s=>{$("notice").textContent=s};
 const esc=s=>String(s??"").replace(/[&<>"']/g,v=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[v]));
 async function api(url,method="GET",data=null){
   const h={"X-CSRF-Token":document.querySelector("meta[name=csrf]").content};
   if(data && !(data instanceof FormData)){h["Content-Type"]="application/json";data=JSON.stringify(data)}
   const res=await fetch(url,{method,headers:h,body:data});const j=await res.json().catch(()=>({error:"Ошибка сервера"}));
   if(!res.ok)throw Error(j.error||"Ошибка сервера");return j;
 }
 const safe=fn=>async e=>{try{await fn(e)}catch(err){msg(err.message)}};
 const form=f=>Object.fromEntries(new FormData(f));let onSave;
 function modal(title,html,button,fn){$("dt").textContent=title;$("fields").innerHTML=html;$("submit").textContent=button;$("error").textContent="";onSave=fn;$("dlg").showModal()}
 $("close").onclick=()=>$("dlg").close();$("df").onsubmit=async e=>{e.preventDefault();$("submit").disabled=true;
  try{await onSave(form(e.currentTarget));$("dlg").close()}catch(err){$("error").textContent=err.message}finally{$("submit").disabled=false}};
 if($("auth")){
  let reg=false;$("switch").onclick=()=>{reg=!reg;$("authTitle").textContent=reg?"Регистрация читателя":"Вход в библиотеку";$("switch").textContent=reg?"Вернуться ко входу":"Зарегистрироваться";$("auth").querySelector("button").textContent=reg?"Создать аккаунт":"Войти"};
  $("auth").onsubmit=safe(async e=>{e.preventDefault();await api("/api/"+(reg?"register":"login"),"POST",form(e.currentTarget));location.href="/"});return;
 }
 $("logout").onclick=safe(async()=>{await api("/api/logout","POST",{});location.href="/"});
 if($("profile"))$("profile").onsubmit=safe(async e=>{e.preventDefault();await api("/api/profile","PATCH",form(e.currentTarget));msg("Профиль сохранён.")});
 let rows=[],page=1,timer,seq=0;
 const button=(act,txt,id="")=>'<button data-act="'+act+'" data-id="'+esc(id)+'">'+txt+'</button>';
 async function load(){
   const token=++seq,q=$("search").value,sort=$("sort").value;
   const j=await api("/api/catalog?"+new URLSearchParams({q,sort,page}));if(token!==seq)return;rows=j.rows;
   $("catalog").innerHTML='<table class="cat"><thead><tr>'+["Код","Книга","Автор","Свободно","Действия"].map(s=>'<th>'+s+'</th>').join("")+'</tr></thead><tbody>'+rows.map(r=>'<tr><td>'+esc(r.code)+'</td><td><strong>'+esc(r.title)+'</strong></td><td>'+esc(r.author)+'</td><td>'+r.available+' из '+r.copies+'</td><td>'+(r.available?button("reserve","Бронь",r.id):"—")+(document.body.dataset.manage==="yes"?button("edit","Правка",r.id):"")+'</td></tr>').join("")+'</tbody></table><div class="pager"><span>Книг: '+j.total+' · Страница '+page+' из '+Math.max(1,Math.ceil(j.total/20))+'</span><div>'+button("prev","Назад")+button("next","Далее")+'</div></div>';
   document.querySelector("[data-act=prev]").disabled=page===1;document.querySelector("[data-act=next]").disabled=page*20>=j.total;
 }
 if($("catalog")){$("search").oninput=()=>{++seq;clearTimeout(timer);page=1;timer=setTimeout(()=>load().catch(e=>msg(e.message)),300)};$("sort").onchange=safe(async()=>{page=1;await load()});load().catch(e=>msg(e.message))}
 const field=(n,k,v)=>'<label>'+n+'<input name="'+k+'" value="'+esc(v)+'" required></label>';
 const refresh=note=>{if(note)sessionStorage.setItem("pm05-note",note);location.reload()};
 const note=sessionStorage.getItem("pm05-note");if(note){msg(note);sessionStorage.removeItem("pm05-note")}
 async function job(kind,data){const {job}=await api("/api/jobs/"+kind,"POST",data);
   while(true){const r=await api("/api/jobs/status/"+job);$("progress").innerHTML='<label>Выполнение · '+r.progress+'%<progress max="100" value="'+r.progress+'"></progress></label>';
    if(r.state==="error")throw Error(r.error);if(r.state==="done"){refresh(typeof r.result==="object"?"Добавлено: "+r.result.added+". Ошибок: "+r.result.errors+".":"Готово: "+r.result);return}
    await new Promise(resolve=>setTimeout(resolve,200));}}
 document.addEventListener("click",safe(async e=>{
   const b=e.target.closest("[data-act]");if(!b)return;const act=b.dataset.act,id=Number(b.dataset.id),book=rows.find(r=>r.id===id)||{};
   if(act==="prev"||act==="next"){page+=act==="next"?1:-1;await load()}
   if(act==="reserve"){modal("Бронирование",'<p><strong>'+esc(book.title)+'</strong><br>'+esc(book.author)+'</p><p>Свободных экземпляров: '+book.available+'</p>',"Забронировать",async()=>{await api("/api/reservations","POST",{book_id:id});location.href="/?tab=records"})}
   if(act==="edit"){modal(id?"Карточка книги":"Новая книга",field("Код","code",book.code)+field("Название","title",book.title)+field("Автор","author",book.author)+field("Экземпляров","copies",book.copies||1)+(id?'<button type="button" id="remove">Удалить книгу</button>':""),"Сохранить",async d=>{await api("/api/books"+(id?"/"+id:""),id?"PATCH":"POST",d);await load()});
    if($("remove"))$("remove").onclick=async()=>{if(confirm("Удалить книгу без истории бронирований?"))try{await api("/api/books/"+id,"DELETE",{});$("dlg").close();await load()}catch(err){$("error").textContent=err.message}}}
   if(["issued","returned","cancelled"].includes(act)){await api("/api/reservations/"+id,"PATCH",{status:act});refresh()}
   if(act==="import"){if(!$("file").files[0])throw Error("Выберите файл");const f=new FormData();f.append("file",$("file").files[0]);await job(act,f)}
   if(act==="backup")await job(act,{});
   if(act==="restore"){const name=$("saved").value;if(!name)throw Error("Нет доступной копии");modal("Восстановить базу?",'<p>Текущие записи будут заменены данными из '+esc(name)+'.</p>',"Восстановить",async()=>job(act,{name}))}
   if(act==="schema"){await api("/api/schema","POST",{version:id});refresh()}
   if(act==="role"){modal("Изменить роль",'<label>Новая роль<select name="role"><option value="reader">Читатель</option><option value="operator">Библиотекарь</option><option value="admin">Администратор</option></select></label>',"Сохранить",async f=>{await api("/api/accounts/"+id,"PATCH",f);refresh()})}
 }));
});
