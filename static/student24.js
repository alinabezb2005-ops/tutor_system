let studentKey='',run24=null,timer24,saveQueue=Promise.resolve(),saveDelay;
const studentPath=()=>'/api/student/'+encodeURIComponent(sName);
const studentFetch=(url,options={})=>fetch(url,{...options,headers:{...options.headers,'X-Student':studentKey}});
const get24=(path,body,method='POST')=>json24(studentPath()+path,{headers:{'X-Student':studentKey,'Content-Type':'application/json'},...(body?{method,body:JSON.stringify(body)}:{})});
by('my-progress').innerHTML=period24();
async function myStats(){
 try{
 const [student,videos]=await Promise.all([get24(''),json24('/api/videos')]);
 progress24=student;library24=videos;update24();
 }catch(e){by('stats24').textContent=e.message}
}
async function watch24(id,el){
 el.disabled=true;
 try{ST.watched=await get24('/watched/'+id,{value:el.checked},'PUT');filterStudentVideos()}
 catch(e){el.checked=!el.checked;showToast(e.message)}finally{el.disabled=false}
}
const last24=(t,results)=>results.find(x=>x.test_id===t.id);
function canStart(t,x){
 return !t.closed&&(!x||x.status==='retry'||x.status==='practice');
}
async function loadStudentTests(){
 const list=by('tests-list-student');
 if(run24)return;
 try{
 const {tests,results}=await get24('/quizzes');
 if(run24)return;
 list.innerHTML=tests.map(t=>{
  const r=last24(t,results),allowed=canStart(t,r);
  const state=t.started?'Начат':r?({accepted:'Принято · '+r.grade,retry:'Назначена пересдача',practice:'Последний результат · '+r.score+'%'})[r.status]||'На проверке':t.closed?'Срок истёк':'Назначен';
  return `<div class="vbox v24"><small>${t.mode==='practice'?'Тренировка':'Контрольная'} · ${esc(t.subject)} · Вопросов: ${t.count} ${t.time_limit?' · '+t.time_limit+' мин':''}</small>
  <b>${esc(t.title)}</b><div>${esc(t.description)}</div>
  <small>${t.deadline?'До '+pretty(t.deadline)+' включительно, МСК · ':''}${state}</small>
  ${allowed?`<button class="vbtn" onclick="start24(${t.id},this)">${t.started?'Продолжить':r?'Пройти снова':'Начать тест'}</button>`:''}</div>`;
 }).join('')||'<div class="vbox">Нет назначенных тестов</div>';
 by('test-results-block').innerHTML=results.length?`<details class="vbox v24"><summary>История попыток · ${results.length}</summary>${results.map(result24).join('')}</details>`:'';
 }catch(e){list.textContent=e.message}
}
function result24(r){
 const status={accepted:'Принято · оценка '+r.grade,practice:'Тренировка',retry:'На пересдачу'}[r.status]||'На проверке у репетитора';
 return `<div class="vbox v24"><b>${esc(r.test_title)}</b><small>${esc(r.date)} · ${status}</small>
 ${r.results?`<strong>${r.score}% · ${r.correct} из ${r.total}</strong><details><summary>Разбор</summary>${reviewRows(r)}</details>`:''}</div>`;
}
function end24(){
 clearInterval(timer24);clearTimeout(saveDelay);run24=null;
 by('test-run-block').replaceChildren();by('test-run-block').style.display='none';
 by('tests-list-student').style.display='';by('test-results-block').style.display='';
}
function finished24(result){
 end24();by('tests-list-student').style.display='none';by('test-results-block').style.display='none';
 by('test-run-block').style.display='';
 by('test-run-block').innerHTML=result24(result)+'<button class="vbtn" onclick="end24();loadStudentTests()">К списку тестов</button>';
}
async function start24(id,b){
 b.disabled=true;
 try{
 const draft=await get24('/quiz/'+id+'/start',{});
 if(draft.result)return finished24(draft.result);
 const run=run24={...draft,tid:id,until:draft.remaining===null?null:Date.now()+draft.remaining*1000};
 by('tests-list-student').style.display='none';by('test-results-block').style.display='none';
 const root=by('test-run-block');root.style.display='';
 root.innerHTML=`<div class="v24"><div class="vhead"><b>${esc(run.title)}</b>
 <div class="vrow"><strong id="timer24"></strong><span id="answered24"></span><small id="saved24">Сохранено</small></div>
 <select class="vfield" id="jump24" onchange="if(this.value)by(this.value).scrollIntoView();this.value=''"></select></div>
 ${run.questions.map((q,i)=>{
  const v=run.answers[i],multi=q.kind==='multi';
  return `<article class="vbox" id="q${i}"><b>${i+1}. ${esc(q.text)}</b>
  ${q.image_url?`<br><img src="${esc(q.image_url)}">`:''}
  ${['text','number'].includes(q.kind)?`<div class="vrow"><input class="vfield" value="${esc(v)}" placeholder="${q.kind==='text'?'Короткий ответ':'Введите число'}" oninput="answer24(${i},this.value,true)"></div>`:
  (multi?'<small>Можно выбрать несколько вариантов</small>':'')+q.options.map((o,j)=>`<label class="vopt"><input type="${multi?'checkbox':'radio'}" name="answer${i}" ${(multi?v?.includes(j):v===j)?'checked':''} onchange="answer24(${i},${multi?"[...document.querySelectorAll('input[name=answer"+i+"]:checked')].map(el=>+el.value)":j})" value="${j}">${esc(o)}</label>`).join('')}</article>`;
 }).join('')}
 <div class="vrow"><button class="vbtn" id="submit24" onclick="submit24(false)">Завершить</button><button class="vbtn alt" onclick="pause24()">Сохранить и выйти</button></div><small>При выходе таймер продолжает идти.</small></div>`;
 count24();if(run.until){timer24=setInterval(tick24,400);tick24()}
 }catch(e){showToast(e.message)}finally{b.disabled=false}
}
function count24(){
 const n=run24.questions.length;
 by('answered24').textContent='Ответов · '+Object.keys(run24.answers).length+' из '+n;
 by('jump24').innerHTML='<option value="">Перейти к вопросу</option>'+run24.questions.map((_,i)=>`<option value="q${i}">${i+1} · ${i in run24.answers?'Готово':'Нет ответа'}</option>`).join('');
}
function tick24(){
 if(!run24?.until)return;
 const left=Math.ceil((run24.until-Date.now())/1000);
 by('timer24').textContent=left>0?Math.floor(left/60)+':'+String(left%60).padStart(2,'0'):'Время вышло';
 if(left<=0&&!run24.busy){clearInterval(timer24);submit24(true)}
}
function answer24(i,v,text=false){
 if(!run24||run24.busy)return;
 if(String(v).trim())run24.answers[i]=v;else delete run24.answers[i];
 by('saved24').textContent='Сохраняем…';count24();clearTimeout(saveDelay);
 if(text)saveDelay=setTimeout(()=>queue24('save'),200);else queue24('save');
}
function queue24(action){
 const run=run24;if(!run)return;
 const payload={id:run.id,answers:{...run.answers}};
 saveQueue=saveQueue.then(async()=>{
  if(run24!==run)return;
  try{
   const data=await get24('/quiz/'+run.tid+'/'+action,payload);
   if(run24!==run)return;
   if(data.result){finished24(data.result);return}
   if(JSON.stringify(payload.answers)===JSON.stringify(run.answers))by('saved24').textContent='Сохранено';
   return true;
  }catch(e){
   if(run24===run){by('saved24').textContent='Не сохранено · '+e.message;run.busy=false;by('submit24').disabled=false;
    if(run.until&&run.until<=Date.now())setTimeout(()=>{if(run24===run)tick24()},5000)}
  }
 });
 return saveQueue;
}
async function pause24(){
 if(!run24||run24.busy)return;
 clearTimeout(saveDelay);
 if(await queue24('save')){end24();loadStudentTests()}
}
function submit24(auto){
 if(!run24||run24.busy)return;
 const left=run24.questions.length-Object.keys(run24.answers).length;
 if(!auto&&!confirm((left?'Без ответа: '+left+'. Они будут засчитаны как ошибки. ':'')+'Завершить тест?'))return;
 run24.busy=true;clearTimeout(saveDelay);by('submit24').disabled=true;
 queue24('submit');
}
