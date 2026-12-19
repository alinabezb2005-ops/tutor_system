const by=id=>document.getElementById(id);
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const pretty=d=>d?d.split('-').reverse().join('.'):'—';
const localDay=(d=new Date())=>new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Moscow'}).format(d);
const classList24=['',...Array.from({length:11},(_,i)=>(i+1)+' класс'),'Студент','Взрослый'];
const classes=(none='Не указан')=>classList24.map(c=>`<option value="${c}">${c||none}</option>`).join('');
const average=values=>values.length?+(values.reduce((a,b)=>a+Number(b),0)/values.length).toFixed(1):'—';
async function json24(path,opt={}){
 const r=await fetch(path,opt);
 const data=await r.json();
 if(!r.ok)throw Error(typeof data.detail==='string'?data.detail:'Проверьте введённые данные');
 return data;
}
function period24(){
 return `<div class="vrow"><select class="vfield" id="period24" onchange="update24()"><option value="all">Всё время</option><option value="month">Этот месяц</option><option value="last">Прошлый месяц</option><option value="30">Последние 30 дней</option><option value="90">Последние 3 месяца</option><option value="school">Учебный год</option><option value="custom">Выбрать даты</option></select>
 <span id="dates24" hidden><input class="vfield" type="date" id="from24" onchange="update24()"> - <input class="vfield" type="date" id="to24" onchange="update24()"></span></div><div id="stats24"></div>`;
}
let progress24, library24=[];
function update24(){
 const st=progress24;if(!st)return;
 const period=by('period24').value,all=period==='all',today=localDay(),[y,m,d]=today.split('-').map(Number);
 const shift=(n,day)=>new Date(Date.UTC(y,m-1+n,day)).toISOString().slice(0,10);
 by('dates24').hidden=period!=='custom';
 let start={month:shift(0,1),last:shift(-1,1),'30':shift(0,d-29),'90':shift(-3,Math.min(d,new Date(Date.UTC(y,m-3,0)).getUTCDate())),school:(m>=9?y:y-1)+'-09-01',custom:by('from24').value}[period];
 let end=period==='last'?shift(0,0):period==='custom'?by('to24').value:today;
 if(!all&&(!start||!end||start>end)){by('stats24').textContent='Укажите начало и конец периода';return}
 const inPeriod=day=>all||!!(day&&day>=start&&day<=end);
 const dated=v=>/^\d{2}\.\d{2}\.\d{4}$/.test(v||'')?v.split('.').reverse().join('-'):'';
 const lessons=(st.schedule||[]).filter(l=>l.status==='completed'&&inPeriod(l.lesson_date||l.marked_at?.slice(0,10)));
 const tasks=(st.tasks||[]).filter(t=>inPeriod(t.issued)),done=tasks.filter(t=>t.status==='done').length;
 const grades=(st.grades||[]).filter(g=>inPeriod(g.iso||dated(g.d)));
 const videos=library24.filter(v=>st.watched?.[v.id]&&inPeriod(st.watched[v.id]));
 const tests=(st.test_results||[]).filter(x=>inPeriod(dated(x.date))&&['accepted','practice'].includes(x.status));
 const materials=(st.completed_materials||[]).filter(id=>inPeriod(st.studied?.[id]));
 const counts=[['Занятий по журналу',lessons.length],['Домашние задания',tasks.length?Math.round(done/tasks.length*100)+'%':'—'],['Средний балл',average(grades.map(g=>g.g))],['Изучено материалов',materials.length],['Видео отмечено',videos.length],['Тестов принято',tests.filter(t=>t.status==='accepted').length]];
 by('stats24').innerHTML=`<b>${esc(st.school_class||'Класс не указан')} · ${esc(st.subject||st.program)}</b>
 <div class="vstats">${counts.map(([k,v])=>`<div>${k}<b>${v}</b></div>`).join('')}</div>
 <small>За всё время учтено занятий, включая быстрые списания: ${st.lessonsTotal||0}. В журнале учитываются уроки из расписания.</small>
 ${!all?'<small>За период показаны только записи с полной датой. Задания отобраны по дате выдачи.</small>':''}
 <div class="vbox"><b>Домашние задания</b><div class="vrow">Выдано · ${tasks.length}　 Принято · ${done}　 На проверке · ${tasks.filter(t=>t.status==='review').length}　 Активно · ${tasks.filter(t=>t.status==='active').length}</div></div>
 <details class="vbox"><summary>Оценки · ${grades.length}</summary>${grades.map(g=>`<div class="vline">${esc(g.d)} · ${esc(g.t)} · <b>${esc(g.g)}</b> ${esc(g.c)}</div>`).join('')}</details>
 <details class="vbox"><summary>Тесты и тренировки · ${tests.length} ${tests.length?' · в среднем '+average(tests.map(t=>t.score))+'%':''}</summary>${tests.map(t=>`<div class="vline">${esc(t.test_title)} · ${esc(t.date)} · ${t.score}%</div>`).join('')}</details>
 <details class="vbox"><summary>Просмотренные видео · ${videos.length}</summary>${videos.map(v=>`<div class="vline">${esc(v.title)} · ${pretty(st.watched[v.id])}</div>`).join('')}</details>
 <details class="vbox"><summary>Проведённые занятия · ${lessons.length}</summary>${lessons.map(l=>`<div class="vline">${esc(l.day)} · ${esc(l.name)} · ${esc(l.completed_topic||l.topic)}</div>`).join('')}</details>`;
}
function displayAnswer(value,opts){
 if(Array.isArray(value))return value.map(v=>displayAnswer(v,opts)).join(', ');
 return esc(opts.length?opts[value]??'Пропуск':value||'Пропуск');
}
function reviewRows(r){
 return (r.results||[]).map(x=>`<div class="vline"><b class="${x.is_correct?'vgood':'vbad'}">${x.is_correct?'✓':'✗'} ${esc(x.question)}</b>
 ${x.image_url?`<br><img src="${esc(x.image_url)}">`:''}<br>Ответ · ${displayAnswer(x.user_answer,x.options||[])}
 ${x.is_correct?'':'<br>Верно · '+displayAnswer(x.correct_answer,x.options||[])}</div>`).join('');
}
