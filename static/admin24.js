by('ns-class').innerHTML=classes();
by('filter24').innerHTML=classes('Все классы');
by('assign-class').innerHTML=classes('Выберите класс');
by('stats-wrap').innerHTML=period24();
function addClass24(){
 const c=by('assign-class').value;
 const names=Object.keys(STUDENTS).filter(n=>c&&STUDENTS[n].school_class===c);
 if(!names.length)return toast('Нет учеников этого класса');
 _testStudents=[...new Set([..._testStudents,...names])];renderTestStudentPicks();
}
function profile24(name){
 const s=STUDENTS[name];
 by('student-modal-inner').innerHTML=`<div class="modal-head"><b>${esc(name)}</b><button class="modal-close" onclick="closeModal('student-modal')">✕</button></div>
 <form class="modal-body" id="profile24"><label class="fl2">Класс</label><select name="school_class" class="fi2">${classes()}</select>
 <label class="fl2">Предмет</label><input class="fi2" name="subject" value="${esc(s.subject)}">
 <label class="fl2">Программа</label><select class="fi2" name="program"></select>
 <label class="fl2">Стоимость занятия, ₽</label><input class="fi2" name="lesson_price" type="number" min="0" step=".01" required value="${s.lesson_price||0}">
 <label class="fl2">Цвет</label><input name="color" type="color" value="${esc(s.color)}">
 <label class="fl2">Новый пароль · оставьте пустым, чтобы сохранить прежний</label><input type="password" autocomplete="new-password" name="password" class="fi2">
 <div class="vrow"><button class="vbtn">Сохранить профиль</button></div></form>`;
 const f=by('profile24');f.elements.school_class.value=s.school_class||'';
 const prog=f.elements.program;prog.innerHTML=by('ns-program').innerHTML;
 if(![...prog.options].some(o=>o.value===s.program))prog.add(new Option(s.program,s.program));
 prog.value=s.program;
 f.onsubmit=async e=>{
  e.preventDefault();const data=Object.fromEntries(new FormData(f));data.lesson_price=+data.lesson_price;
  if(!data.password)delete data.password;
  try{await json24('/api/admin/students/'+encodeURIComponent(name),{method:'PUT',headers:H(),body:JSON.stringify(data)});
   closeModal('student-modal');by('filter24').value='';await loadStudents();toast('Профиль сохранён');
  }catch(e){toast(e.message)}
 };
}
function suggest24(){
 const st=STUDENTS[by('sub-student').value]||{},sub=st.current_sub;
 const last=(st.payments||[]).find(p=>p.type==='Абонемент'&&p.lessons);
 by('sub-price').value=sub?.price??st.last_sub?.price??last?.amount??'';
 by('sub-lessons').value=sub?.lessons_total??st.last_sub?.lessons??last?.lessons??8;
 by('paid-on').value=localDay();by('paid-on').max=localDay();
 by('sub-paid').value='true';by('paid-on').disabled=false;by('sub-note').value='';
}
let active24=[];
function payment24(s,i){
 active24[i]=s;
 return s.paid===false?`<div class="vrow"><small>Не оплачен</small><input class="vfield" type="date" id="paydate${i}" max="${localDay()}" value="${localDay()}"><button class="vbtn alt" onclick="paySub24(${i},this)">Отметить оплаченным</button></div>`:'';
}
async function paySub24(i,btn){
 const s=active24[i];btn.disabled=true;
 try{await json24('/api/admin/pay-sub',{method:'POST',headers:H(),body:JSON.stringify({student:s.name,key:s.key,date:by('paydate'+i).value})});
 await loadStudents();await loadFinance();toast('Оплата учтена')}
 catch(e){toast(e.message)}finally{btn.disabled=false}
}
async function createSub(){
 const student=by('sub-student').value,lessons=+by('sub-lessons').value,price=+by('sub-price').value,paid=by('sub-paid').value==='true';
 if(!student||!Number.isInteger(lessons)||lessons<1||price<0||!by('sub-price').value||paid&&!by('paid-on').value)return toast('Проверьте ученика, число занятий, цену и дату');
 if(STUDENTS[student]?.current_sub&&!confirm('У ученика ещё есть абонемент. Заменить его? Оставшиеся занятия не переносятся.'))return;
 const btn=by('new-sub24');if(btn.disabled)return;btn.disabled=true;
 try{await json24('/api/admin/subscription',{method:'POST',headers:H(),body:JSON.stringify({student,lessons,price,paid,note:by('sub-note').value,paid_on:paid?by('paid-on').value:null})});
 await loadStudents();await loadFinance();suggest24();toast('Абонемент создан')}
 catch(e){toast(e.message)}finally{btn.disabled=false}
}
let reviews24=[];
function renderTestsDone(tests){
 reviews24=tests.flatMap(t=>t.results.map(r=>({...r,student:r.student}))).sort((a,b)=>(b.at||0)-(a.at||0));
 const pending=reviews24.filter(x=>(x.status||'pending')==='pending').length;
 by('waiting24').textContent='На проверке · '+pending;
 by('tests-done-admin').innerHTML=reviews24.map((r,i)=>{
  const wait=(r.status||'pending')==='pending';
  if(wait!==(_adminTestTab==='waiting'))return '';
  return `<div class="vbox v24"><b>${esc(r.student)} · ${esc(r.test_title)}</b><small>${esc(r.date)} · ${({practice:'Тренировка',accepted:'Принято',retry:'Назначена пересдача'})[r.status]||'На проверке'}</small>
  <div>${r.correct} из ${r.total} · ${r.score}% · оценка ${r.grade}</div>
  <details><summary>Разбор ответов</summary>${reviewRows(r)}</details>
  ${wait?`<div class="vrow"><button class="vbtn" onclick="decide24(${i},true)">Принять</button><button class="vbtn alt" onclick="decide24(${i},false)">На пересдачу</button></div>`:''}</div>`;
 }).join('')||'<div class="vbox">Здесь пока нет работ</div>';
}
async function decide24(i,accept){
 const r=reviews24[i];
 if(!confirm((accept?'Поставить оценку '+r.grade:'Назначить пересдачу')+' · '+r.student+'?'))return;
 try{await json24('/api/admin/review',{method:'POST',headers:H(),body:JSON.stringify({student:r.student,id:r.test_id,attempt:r.attempt,accept})});
 await loadStudents();await loadTestsAdmin();toast('Сохранено')}catch(e){toast(e.message)}
}
function question24(q,i){
 const kind=q.kind||'single',multi=kind==='multi';
 const selector=`<select class="fi2" onchange="changeKind24(${i},this.value)">${Object.entries({single:'Один вариант',multi:'Несколько вариантов',number:'Число',text:'Короткий ответ'}).map(([v,k])=>`<option value="${v}" ${v===kind?'selected':''}>${k}</option>`).join('')}</select>`;
 if(['number','text'].includes(kind))return selector+`<label class="fl2">Правильный ответ ${kind==='text'?'· с учётом регистра':''}</label><input class="fi2" value="${esc(q.correct)}" oninput="_tq[${i}].correct=this.value">`;
 return selector+'<div class="vnote">Отметьте правильные варианты</div>'+q.options.map((o,j)=>`<label class="vrow"><input type="${multi?'checkbox':'radio'}" name="tq${i}" ${(multi?q.correct.includes(j):q.correct===j)?'checked':''} onchange="choose24(${i},${j},this.checked)"><input class="fi2" style="flex:1" placeholder="Вариант ${j+1}" value="${esc(o)}" oninput="_tq[${i}].options[${j}]=this.value"></label>`).join('');
}
function changeKind24(i,kind){Object.assign(_tq[i],{kind,correct:kind==='multi'?[]:kind==='single'?0:''});tqRender()}
function choose24(i,j,on){const q=_tq[i];q.correct=q.kind==='multi'?(on?[...q.correct,j]:q.correct.filter(x=>x!==j)):j}
function pack24(q,i){
 const kind=q.kind||'single',item={text:q.text.trim(),kind,image_url:q.image_url||'',options:[],correct:q.correct};
 if(!item.text)throw Error('Заполните вопрос '+(i+1));
 if(['single','multi'].includes(kind)){
 const ids=q.options.map((o,j)=>j).filter(j=>q.options[j].trim());
 const keys=(kind==='multi'?q.correct:[q.correct]).map(j=>ids.indexOf(j));
 if(ids.length<2||!keys.length||keys.includes(-1))throw Error('Вопрос '+(i+1)+' · заполните варианты и отметьте верные');
 item.options=ids.map(j=>q.options[j].trim());item.correct=kind==='multi'?keys:keys[0];
 }else if(!String(q.correct).trim()||kind==='number'&&!Number.isFinite(Number(String(q.correct).replace(',','.').replace('−','-'))))throw Error('Проверьте ответ '+(i+1));
 return item;
}
