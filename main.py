"""
Кабинет репетитора Котельникова Ильи Станиславовича
FastAPI + JSON + Telegram Bot
"""
import json, os, hashlib, asyncio, threading, re
from datetime import datetime, date, timedelta
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Request, UploadFile, File, Form
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

try:
    from telegram import Update
    from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters, ContextTypes
    TG_AVAILABLE = True
except ImportError:
    TG_AVAILABLE = False

# ── CONFIG ──────────────────────────────────────────────────────────────────
BOT_TOKEN      = os.getenv("BOT_TOKEN", "ВСТАВЬ_ТОКЕН_СЮДА")
ADMIN_ID       = int(os.getenv("ADMIN_ID", "0"))
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "ilya2024")
NOTIFY_HOUR    = int(os.getenv("NOTIFY_HOUR", "9"))
TZ_OFFSET      = int(os.getenv("TZ_OFFSET", "3"))

DATA_DIR   = Path("data")
UPLOAD_DIR = Path("static/uploads")
for d in [DATA_DIR, UPLOAD_DIR, Path("static")]:
    d.mkdir(parents=True, exist_ok=True)

STUDENTS_FILE  = DATA_DIR / "students.json"
KNOWLEDGE_FILE = DATA_DIR / "knowledge.json"
PROGRAMS_FILE  = DATA_DIR / "programs.json"
FINANCE_FILE   = DATA_DIR / "finance.json"
TG_CHATS_FILE  = DATA_DIR / "tg_chats.json"

def load_json(p, d):
    if not p.exists(): return d
    with p.open(encoding="utf-8") as f: return json.load(f)

def save_json(p, d):
    tmp=Path(str(p)+".tmp")
    with tmp.open("w",encoding="utf-8") as out: json.dump(d,out,ensure_ascii=False,indent=2)
    tmp.replace(p)

def get_students():   return load_json(STUDENTS_FILE, {})
def save_students(d): save_json(STUDENTS_FILE, d)
def get_knowledge():  return load_json(KNOWLEDGE_FILE, [])
def save_knowledge(d):save_json(KNOWLEDGE_FILE, d)
def get_finance():    return load_json(FINANCE_FILE, {"monthly": {}})
def save_finance(d):  save_json(FINANCE_FILE, d)
def get_tg_chats():   return load_json(TG_CHATS_FILE, {})
def save_tg_chats(d): save_json(TG_CHATS_FILE, d)
def get_programs():   return load_json(PROGRAMS_FILE, {
    "Математика ЕГЭ профиль": ["Алгебра","Геометрия","Тригонометрия","Производные","Интегралы","Задачи ЕГЭ"],
    "Химия ЕГЭ":              ["Неорганическая химия","Органическая химия","Расчётные задачи","Электрохимия"],
    "Математика базовый":     ["Алгебра","Геометрия","Статистика"],
    "Химия 8-9 класс":        ["Введение в химию","Неорганическая химия","Реакции"],
    "Индивидуальная":         []
})

def hash_pw(pw):   return hashlib.sha256(pw.encode()).hexdigest()
def today_str():   return date.today().strftime("%d.%m")
def now_time():    return datetime.now().strftime("%H:%M")
def month_key():   return calendar_now().strftime("%Y-%m")

def add_monthly_revenue(amount: float, month=None):
    f = get_finance(); mk = month or month_key()
    f["monthly"].setdefault(mk, {"revenue": 0, "lessons": 0})
    f["monthly"][mk]["revenue"] += amount; save_finance(f)

def add_monthly_lesson():
    f = get_finance(); mk = month_key()
    f["monthly"].setdefault(mk, {"revenue": 0, "lessons": 0})
    f["monthly"][mk]["lessons"] += 1; save_finance(f)

tg_app_ref = None

# ── APP ─────────────────────────────────────────────────────────────────────
app = FastAPI(title="Кабинет репетитора")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
if Path("static").exists():
    app.mount("/static", StaticFiles(directory="static"), name="static")

def require_admin(r: Request):
    if r.headers.get("X-Admin-Token","") != hash_pw(ADMIN_PASSWORD):
        raise HTTPException(401, "Нет доступа")

@app.get("/",      response_class=HTMLResponse)
async def root():  return FileResponse("static/cabinet.html")
@app.get("/admin", response_class=HTMLResponse)
async def admin(): return FileResponse("static/admin.html")

# ── AUTH ─────────────────────────────────────────────────────────────────────
class LoginReq(BaseModel):    name: str; password: str
class AdminLoginReq(BaseModel): password: str

@app.post("/api/login")
async def login(req: LoginReq):
    s = get_students()
    if req.name not in s: raise HTTPException(404, "Не найден")
    if s[req.name].get("password","1234") != req.password: raise HTTPException(403, "Неверный пароль")
    st = student_view(s[req.name])
    return {"session":session_for(req.name),"ok": True, "student": st, "name": req.name}

@app.post("/api/admin/login")
async def admin_login(req: AdminLoginReq):
    if req.password != ADMIN_PASSWORD: raise HTTPException(403)
    return {"ok": True, "token": hash_pw(ADMIN_PASSWORD)}

# ── STUDENTS ─────────────────────────────────────────────────────────────────
@app.get("/api/student/{name}")
async def get_student(name: str):
    s = get_students()
    if name not in s: raise HTTPException(404)
    return student_view(s[name])

@app.get("/api/students")
async def list_students(r: Request):
    require_admin(r)
    s = get_students()
    return [{"name":k, **{kk:vv for kk,vv in v.items() if kk not in ("password","drafts")}} for k,v in s.items()]

def empty_student(name, pw, color, subject, program, topics, lp, sp, sl):
    return {
        "password":pw, "color":color, "subject":subject,
        "program":program, "program_topics":topics,
        "streak":0, "lessonsTotal":0, "avgGrade":0, "doneTasks":0,
        "progress":[{"t":t,"p":0} for t in topics[:6]],
        "achievements":[], "tasks":[], "grades":[], "schedule":[],
        "completed_lessons":[], "materials":[],
        "messages":[{"f":"tutor","text":"Привет! Добро пожаловать в кабинет 👋","time":now_time()}],
        "next":None, "created":today_str(),
        "lesson_price":lp, "subscription_price":sp, "subscription_lessons":sl,
        "current_sub":None, "balance":0, "payments":[], "tg_id":None,
        "recurring_schedule":[]
    }

class NewStudent(BaseModel):
    school_class:str=""
    name:str; password:str="1234"; subject:str=""; program:str="Индивидуальная"
    color:str="#4a7c59"; lesson_price:float=0; subscription_price:float=0; subscription_lessons:int=8

@app.post("/api/admin/students")
async def create_student(req: NewStudent, r: Request):
    require_admin(r)
    s = get_students()
    if "/" in req.name or not req.name.strip(): raise HTTPException(400,"Проверьте имя")
    if req.name in s: raise HTTPException(400, "Уже существует")
    topics = get_programs().get(req.program, [])
    s[req.name] = empty_student(req.name, req.password, req.color,
        req.subject or req.program, req.program, topics,
        req.lesson_price, req.subscription_price, req.subscription_lessons)
    s[req.name]["school_class"]=req.school_class
    save_students(s); return {"ok":True,"name":req.name}

@app.put("/api/admin/students/{name}")
async def update_student(name:str, data:dict, r:Request):
    require_admin(r)
    s = get_students()
    if name not in s: raise HTTPException(404)
    allowed = {"school_class","color","subject","program","streak","lessonsTotal","avgGrade","doneTasks",
               "next","program_topics","progress","lesson_price","subscription_price",
               "subscription_lessons","tg_id","recurring_schedule","password"}
    if data.get("program") and data["program"]!=s[name].get("program"):
        topics=get_programs().get(data["program"],[])
        st=s[name]
        st.setdefault("saved_topics",{})[st.get("program","")]=st.get("progress",[])
        st["program_topics"]=topics
        st["progress"]=st["saved_topics"].get(data["program"],[{"t":t,"p":0} for t in topics])
    if data.get("password"): revoke(name)
    for k,v in data.items():
        if k in allowed: s[name][k] = v
    save_students(s); return {"ok":True}

@app.get("/api/admin/student-password/{name}")
async def get_student_password(name:str, r:Request):
    """Получить пароль ученика (только для репетитора)"""
    require_admin(r)
    s = get_students()
    if name not in s: raise HTTPException(404)
    return {"password": s[name].get("password","1234")}

@app.get("/api/admin/students-with-passwords")
async def get_students_with_passwords(r:Request):
    """Все ученики с паролями для панели репетитора"""
    require_admin(r)
    s = get_students()
    return {name: {"password": st.get("password","1234")} for name,st in s.items()}

@app.delete("/api/admin/students/{name}")
async def delete_student(name:str, r:Request):
    require_admin(r)
    revoke(name)
    s = get_students()
    if name not in s: raise HTTPException(404)
    del s[name]; save_students(s); return {"ok":True}

# ── FINANCE ───────────────────────────────────────────────────────────────────
class SubReq(BaseModel):
    paid_on:Optional[date]=None
    student:str; lessons:int=8; price:float=0; paid:bool=True; note:str=""

@app.post("/api/admin/subscription")
async def create_subscription(req:SubReq, r:Request):
    require_admin(r)
    s = get_students()
    if req.student not in s: raise HTTPException(404)
    st = s[req.student]
    if req.lessons<1 or req.price<0: raise HTTPException(400,"Проверьте цену и число уроков")
    retire24(st)
    sub=st["current_sub"]=dict(type="subscription",lessons_total=req.lessons,lessons_left=req.lessons,
        price=req.price,paid=False,date=calendar_now().strftime("%d.%m.%Y"),created_on=day24(),key=uid(),note=req.note)
    st["last_sub"]={"lessons":req.lessons,"price":req.price}
    if req.paid:record_sub(st,sub,req.paid_on or calendar_now().date())
    save_students(s)
    return {"ok":True}

class PaymentReq(BaseModel):
    paid_on:Optional[date]=None
    student:str; amount:float; payment_type:str="Оплата"; note:str=""

@app.post("/api/admin/payment")
async def add_payment(req:PaymentReq, r:Request):
    require_admin(r)
    s = get_students()
    if req.student not in s: raise HTTPException(404)
    st = s[req.student]
    st.setdefault("payments",[])
    when=req.paid_on or calendar_now().date()
    if when>calendar_now().date(): raise HTTPException(400,"Дата оплаты ещё не наступила")
    st["payments"].insert(0,{"date":when.strftime("%d.%m.%Y"),"type":req.payment_type,"amount":req.amount,"paid":True,"note":req.note})
    st["balance"] = st.get("balance",0) + req.amount
    add_monthly_revenue(req.amount,when.strftime("%Y-%m")); save_students(s); return {"ok":True}

_QUICK_LAST = {}
def _quick_dup(kind, name):
    """Защита от случайного двойного клика: то же быстрое действие у того же ученика
    в пределах 2 секунд игнорируется."""
    import time as _t
    k = (kind, name); now = _t.time()
    if now - _QUICK_LAST.get(k, 0) < 2: return True
    _QUICK_LAST[k] = now; return False

@app.post("/api/admin/conduct-lesson")
async def conduct_lesson(data:dict, r:Request):
    """Быстрое «Провести»: списывает один урок с абонемента (или фиксирует долг).
    Расписание НЕ затрагивается — так учитываются двойные занятия."""
    require_admin(r)
    name = data.get("student","")
    s = get_students()
    if name not in s: raise HTTPException(404)
    if _quick_dup("conduct", name):
        return {"ok":True,"message":"Нажатие повторилось — урок не списан второй раз"}
    st = s[name]; sub = st.get("current_sub"); msg = ""
    if sub and sub.get("lessons_left",0) > 0:
        sub["lessons_left"] -= 1
        msg = f"Урок списан. Осталось: {sub['lessons_left']}/{sub['lessons_total']}"
        if sub["lessons_left"] == 0: retire24(st); msg += " — абонемент закончился!"
    else:
        price = st.get("lesson_price",0); st["balance"] = st.get("balance",0) - price
        msg = f"Разовый урок. {'Долг: '+str(price)+' ₽' if price else ''}"
    st["lessonsTotal"] = st.get("lessonsTotal",0) + 1
    add_monthly_lesson(); save_students(s); return {"ok":True,"message":msg}

@app.post("/api/admin/cancel-lesson")
async def cancel_lesson(data:dict, r:Request):
    """Быстрая отмена: убирает один списанный урок (возврат в абонемент).
    Расписание НЕ затрагивается."""
    require_admin(r)
    name = data.get("student","")
    s = get_students()
    if name not in s: raise HTTPException(404)
    if _quick_dup("cancel", name):
        return {"ok":True,"message":"Нажатие повторилось — урок не возвращён второй раз"}
    st = s[name]; sub = st.get("current_sub"); msg = ""
    if sub:
        sub["lessons_left"] = min(sub["lessons_left"]+1, sub["lessons_total"])
        msg = f"Урок возвращён. Осталось: {sub['lessons_left']}/{sub['lessons_total']}"
    else:
        price = st.get("lesson_price",0); st["balance"] = st.get("balance",0) + price
        msg = f"Урок отменён. {'Долг уменьшен на '+str(price)+' ₽' if price else ''}"
    st["lessonsTotal"] = max(0, st.get("lessonsTotal",0) - 1)
    f = get_finance(); mk = month_key()
    if mk in f["monthly"]: f["monthly"][mk]["lessons"] = max(0,f["monthly"][mk].get("lessons",0)-1)
    save_finance(f); save_students(s); return {"ok":True,"message":msg}

@app.post("/api/admin/adjust-lessons")
async def adjust_lessons(data:dict, r:Request):
    """Ручная правка остатка занятий в абонементе (с журналом изменений)."""
    require_admin(r)
    name = data.get("student","")
    s = get_students()
    if name not in s: raise HTTPException(404)
    st = s[name]; sub = st.get("current_sub")
    try: new_left = int(data.get("lessons_left"))
    except (TypeError, ValueError): raise HTTPException(400, "Укажи целое число")
    if not sub: raise HTTPException(400, "У ученика нет активного абонемента")
    total = sub.get("lessons_total", 0)
    if new_left < 0 or new_left > total: raise HTTPException(400, f"Остаток должен быть от 0 до {total}")
    old = sub.get("lessons_left", 0)
    st.setdefault("sub_adjustments", []).insert(0, {"at":datetime.now().strftime("%Y-%m-%d %H:%M"),"from":old,"to":new_left})
    if new_left == 0: retire24(st)
    else: sub["lessons_left"] = new_left
    save_students(s)
    return {"ok":True,"message":f"Остаток исправлен: было {old}, стало {new_left} из {total}"}

@app.post("/api/admin/writeoff-debt")
async def writeoff_debt(data:dict, r:Request):
    require_admin(r)
    name = data.get("student","")
    s = get_students()
    if name not in s: raise HTTPException(404)
    st = s[name]; bal = st.get("balance",0)
    if bal >= 0: return {"ok":True,"message":"Долгов нет"}
    debt = -bal; st["balance"] = 0
    st.setdefault("payments",[])
    st["payments"].insert(0,{"date":today_str(),"type":"Списание долга","amount":0,"paid":True,"note":f"Долг {debt:.0f} ₽ списан"})
    save_students(s); return {"ok":True,"message":f"Долг {debt:.0f} ₽ списан"}

@app.get("/api/admin/finance-summary")
async def finance_summary(r:Request):
    require_admin(r)
    s = get_students(); f = get_finance(); mk = month_key()
    md = f["monthly"].get(mk,{"revenue":0,"lessons":0})
    debtors=[]; active_subs=[]; total_debt=total_prepay=0
    for name,st in s.items():
        bal=st.get("balance",0)
        if bal<0: debtors.append({"name":name,"debt":-bal}); total_debt+=-bal
        elif bal>0: total_prepay+=bal
        sub=st.get("current_sub")
        if sub: active_subs.append({"name":name,"key":sub.get("key"),"paid":sub.get("paid"),"paid_on":sub.get("paid_on"),"lessons_left":sub.get("lessons_left",0),"lessons_total":sub.get("lessons_total",0)})
    return {"unpaid":[dict(sub,name=n) for n,st in s.items() for sub in st.get("unpaid24",[])],"month_revenue":md["revenue"],"month_lessons":md["lessons"],"total_debt":total_debt,
            "total_prepay":total_prepay,"debtors":debtors,"active_subscriptions":active_subs,"monthly_history":f["monthly"]}

# ── TASKS ─────────────────────────────────────────────────────────────────────
class TaskReq(BaseModel):
    student:str; title:str; subj:str; due:str=""; priority:str="normal"

@app.post("/api/admin/task")
async def add_task(req:TaskReq, r:Request):
    require_admin(r)
    s = get_students()
    if req.student not in s: raise HTTPException(404)
    st = s[req.student]; st.setdefault("tasks",[])
    tid = max((t["id"] for t in st["tasks"]),default=0)+1
    st["tasks"].append({"issued":day24(),"id":tid,"title":req.title,"subj":req.subj,
        "due":req.due or str(date.today()),"status":"active","pri":req.priority,
        "photo_url":"","answer_url":"","answer_date":""})
    save_students(s); return {"ok":True,"id":tid}

@app.post("/api/admin/task-with-photo")
async def add_task_with_photo(r:Request,
    student:str=Form(...), title:str=Form(...), subj:str=Form(...),
    due:str=Form(""), priority:str=Form("normal"),
    photo:Optional[UploadFile]=File(None),
    photo2:Optional[UploadFile]=File(None),
    photo3:Optional[UploadFile]=File(None),
    photo4:Optional[UploadFile]=File(None),
    photo5:Optional[UploadFile]=File(None)):
    require_admin(r)
    s = get_students()
    if student not in s: raise HTTPException(404)
    st = s[student]; st.setdefault("tasks",[])
    tid = max((t["id"] for t in st["tasks"]),default=0)+1
    photo_urls = []
    for i, p in enumerate([photo, photo2, photo3, photo4, photo5], 1):
        if p and p.filename:
            safe = f"task_{student.replace(' ','_')}_{tid}_{i}_{p.filename}"
            with open(UPLOAD_DIR/safe,"wb") as f_: f_.write(await p.read())
            photo_urls.append(f"/static/uploads/{safe}")
    photo_url = photo_urls[0] if photo_urls else ""
    st["tasks"].append({"issued":day24(),"id":tid,"title":title,"subj":subj,
        "due":due or str(date.today()),"status":"active","pri":priority,
        "photo_url":photo_url,"photo_urls":photo_urls,
        "answer_url":"","answer_urls":[],"answer_date":""})
    save_students(s)
    tg_id = st.get("tg_id")
    if tg_id and tg_app_ref:
        try:
            bot = tg_app_ref.bot
            await bot.send_message(tg_id, f"📚 Новое задание!\n*{subj}*: {title}\nСрок: {due or 'не указан'}", parse_mode="Markdown")
            for url in photo_urls:
                fname = url.split("/")[-1]
                fpath = UPLOAD_DIR/fname
                # Определяем тип файла
                is_pdf = fname.lower().endswith('.pdf')
                is_doc = any(fname.lower().endswith(ext) for ext in ['.doc','.docx','.txt'])
                if is_pdf or is_doc:
                    await bot.send_document(tg_id, open(fpath,"rb"), caption=f"📎 Файл к заданию: {fname}")
                else:
                    await bot.send_photo(tg_id, open(fpath,"rb"), caption="📎 Фото задания")
        except: pass
    return {"ok":True,"id":tid,"photo_url":photo_url,"photo_urls":photo_urls}

# Ученик меняет статус на "review" (на проверке)
@app.patch("/api/student/{name}/task/{task_id}/review")
async def task_to_review(name:str, task_id:int):
    s = get_students()
    if name not in s: raise HTTPException(404)
    for t in s[name].get("tasks",[]):
        if t["id"] == task_id:
            t["status"] = "review"; break
    save_students(s)
    # уведомляем репетитора
    if ADMIN_ID and tg_app_ref:
        try:
            task = next((t for t in s[name].get("tasks",[]) if t["id"]==task_id), {})
            await tg_app_ref.bot.send_message(ADMIN_ID,
                f"📬 *{name}* сдал(а) задание на проверку!\n*{task.get('subj','')}*: {task.get('title','')}",
                parse_mode="Markdown")
        except: pass
    return {"ok":True}

# Репетитор одобряет (done) или возвращает (active)
@app.patch("/api/admin/task/{name}/{task_id}/status")
async def set_task_status(name:str, task_id:int, data:dict, r:Request):
    require_admin(r)
    s = get_students()
    if name not in s: raise HTTPException(404)
    new_status = data.get("status","done")
    grade = data.get("grade",0)
    grade_comment = data.get("grade_comment","")
    for t in s[name].get("tasks",[]):
        if t["id"] == task_id:
            t["status"] = new_status
            s[name]["doneTasks"]=sum(x.get("status")=="done" for x in s[name]["tasks"])
            if new_status == "done":
                t["finished"]=day24()
                if grade: t["grade"] = grade; t["grade_comment"] = grade_comment
            break
    save_students(s); return {"ok":True}

# Сдать фото ответа (до 5 фото, с камеры или галереи)
SUBMIT_LOCK = asyncio.Lock()

@app.post("/api/student/{name}/task/{task_id}/answer")
async def submit_answer(name:str, task_id:int,
    photo:Optional[UploadFile]=File(None),
    photo2:Optional[UploadFile]=File(None),
    photo3:Optional[UploadFile]=File(None),
    photo4:Optional[UploadFile]=File(None),
    photo5:Optional[UploadFile]=File(None)):
    # Сначала читаем файлы в память (вне блокировки)
    incoming = []
    for p in [photo, photo2, photo3, photo4, photo5]:
        if p and p.filename:
            data = await p.read()
            if data: incoming.append((p.filename, data))
    if not incoming: raise HTTPException(400, "Нет фото")

    new_files = []   # [(url, path)] — только реально новые фото
    async with SUBMIT_LOCK:   # параллельные клики обрабатываются по очереди
        s = get_students()
        if name not in s: raise HTTPException(404)
        task = next((t for t in s[name].get("tasks",[]) if t["id"]==task_id), None)
        if not task: raise HTTPException(404)
        in_review = task.get("status") == "review"
        hashes = set(task.get("answer_hashes", [])) if in_review else set()
        answer_urls = list(task.get("answer_urls", []))
        for fname, data in incoming:
            h = hashlib.sha1(data).hexdigest()
            if h in hashes: continue            # такое фото уже загружено — дубль
            hashes.add(h)
            safe = f"answer_{name.replace(' ','_')}_{task_id}_{h[:10]}_{fname}"
            with open(UPLOAD_DIR/safe,"wb") as f_: f_.write(data)
            url = f"/static/uploads/{safe}"
            answer_urls.append(url); new_files.append((url, UPLOAD_DIR/safe))
        if new_files:
            task["answer_url"] = answer_urls[0]
            task["answer_urls"] = answer_urls
            task["answer_hashes"] = sorted(hashes)
            task["answer_date"] = today_str()
            task["answer_comment"] = task.get("answer_comment","") if in_review else ""
            task["status"] = "review"
            save_students(s)
        task_title = f"{task.get('subj','')}: {task.get('title','')}"
        result_urls = list(answer_urls)

    if not new_files:   # всё — дубли: ничего не сохраняем и не шлём
        return {"ok":True,"duplicate":True,"answer_url":result_urls[0] if result_urls else "","answer_urls":result_urls}

    if ADMIN_ID and tg_app_ref:
        failed = 0
        try:
            await tg_app_ref.bot.send_message(ADMIN_ID,
                f"📬 *{name}* сдал(а) задание!\n*{task.get('subj','')}*: {task.get('title','')}\nНовых фото: {len(new_files)}",
                parse_mode="Markdown")
        except Exception as e: print("tg msg error:", e)
        for url, path in new_files:
            try:
                with open(path,"rb") as fh:
                    await tg_app_ref.bot.send_photo(ADMIN_ID, fh, caption=f"Ответ: {name}")
            except Exception as e:
                failed += 1; print("tg photo error:", e)
        if failed:
            try: await tg_app_ref.bot.send_message(ADMIN_ID, f"⚠️ {failed} фото от {name} не удалось отправить сюда — они есть на платформе.")
            except Exception: pass
    return {"ok":True,"answer_url":result_urls[0],"answer_urls":result_urls}

@app.patch("/api/student/{name}/task/{task_id}/comment")
async def add_answer_comment(name:str, task_id:int, data:dict):
    """Ученик добавляет комментарий к сданному заданию"""
    s = get_students()
    if name not in s: raise HTTPException(404)
    task = next((t for t in s[name].get("tasks",[]) if t["id"]==task_id), None)
    if not task: raise HTTPException(404)
    task["answer_comment"] = data.get("comment","")
    save_students(s)
    return {"ok":True}


class GradeReq(BaseModel):
    student:str; subject:str; topic:str; grade_type:str="Оценка"; grade:int; comment:str=""

@app.post("/api/admin/grade")
async def add_grade(req:GradeReq, r:Request):
    require_admin(r)
    if req.grade not in (2,3,4,5): raise HTTPException(400)
    s = get_students()
    if req.student not in s: raise HTTPException(404)
    st = s[req.student]; st.setdefault("grades",[])
    st["grades"].insert(0,{"iso":day24(),"d":today_str(),"s":req.subject,"t":req.topic,
                            "tp":req.grade_type,"g":req.grade,"c":req.comment})
    g = st["grades"]
    st["avgGrade"]=round(sum(x["g"] for x in g[:10])/min(len(g),10),1)
    save_students(s); return {"ok":True}


# ── ДАТЫ ЗАНЯТИЙ (новый механизм: lesson_date) ───────────────────────────────
_MONTHS_RU = {"января":1,"февраля":2,"марта":3,"апреля":4,"мая":5,"июня":6,
              "июля":7,"августа":8,"сентября":9,"октября":10,"ноября":11,"декабря":12}

def parse_lesson_date(day_str, reference=None):
    """Возвращает дату занятия строкой YYYY-MM-DD или None, если распознать нельзя.
    None означает «старый механизм»: занятие считается по дате нажатия кнопки."""
    if not day_str: return None
    t = str(day_str).strip().lower()
    today = reference or calendar_now().date()
    try:
        m = re.search(r"(\d{4})-(\d{2})-(\d{2})", t)
        if m: return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        m = re.search(r"(\d{1,2})\.(\d{1,2})(?:\.(\d{4}|\d{2})\b)?", t)
        if m:
            d_, mo_, y_ = int(m.group(1)), int(m.group(2)), m.group(3)
        else:
            m = re.search(r"(\d{1,2})\s+([а-яё]+)\.?(?:\s+(\d{4}))?", t)
            if not m: return None
            mo_ = _MONTHS_RU.get(m.group(2).rstrip(".,"))
            if not mo_: return None
            d_, y_ = int(m.group(1)), m.group(3)
        if y_:
            return date(int(y_) + (2000 if len(y_)==2 else 0), mo_, d_).isoformat()
        cand = date(today.year, mo_, d_)
        if cand < today - timedelta(days=150): cand = date(today.year + 1, mo_, d_)
        return cand.isoformat()
    except Exception:
        return None


# Витрина расписания. Для старых записей не меняем дату в журнале.
def calendar_now():
    return datetime.utcnow() + timedelta(hours=TZ_OFFSET)

def calendar_date(lesson, today):
    raw = str(lesson.get("lesson_date") or lesson.get("day") or "").lower()
    iso = parse_lesson_date(raw, today)
    if not iso:
        return None
    day = date.fromisoformat(iso)
    if not re.search(r"\b\d{4}\b|\d{1,2}\.\d{1,2}\.\d{2}\b", raw):
        # Без года показываем только ближайший сезон. Не возвращаем старые
        # декабрьские занятия в список на следующий декабрь после Нового года.
        if day > today + timedelta(days=183):
            return None
        match = re.match(r"\s*([а-яё]+)", raw)
        if match:
            weekdays = ("пн","вт","ср","чт","пт","сб","вс")
            full = ("понедельник","вторник","среда","четверг","пятница","суббота","воскресенье")
            label = match[1]
            if label in weekdays + full and label not in (weekdays[day.weekday()], full[day.weekday()]):
                return None
    return day

def lesson_minutes(value):
    times = re.findall(r"(?<!\d)([01]?\d|2[0-3])\s*[:.]\s*([0-5]\d)(?!\d)", str(value))
    return [int(h)*60 + int(m) for h,m in times[:2]]

def upcoming_for_student(st, now):
    today = now.date()
    current = now.hour * 60 + now.minute
    candidates = []
    for lesson in st.get("schedule", []):
        if lesson.get("status","planned") != "planned":
            continue
        day = calendar_date(lesson, today)
        times = lesson_minutes(lesson.get("time",""))
        if not day or day < today or not times:
            continue
        start = times[0]
        end = times[1] if len(times)>1 and times[1]>start else start+60
        if day == today and current >= end:
            continue
        candidates.append((day, start, lesson, day == today and current >= start))
    if not candidates:
        return None
    day, _, lesson, ongoing = min(candidates, key=lambda row:row[:2])
    return {**{k:lesson.get(k,"") for k in ("day","time","name","topic","zoom_link")},
            "ongoing":ongoing, "lesson_date":day.isoformat()}

def student_view(record):
    st = dict(record)
    st.pop("password", None)
    st.pop("drafts",None)
    recalc(st)
    st.pop("test_results",None)
    st["next"] = upcoming_for_student(st, calendar_now())
    return st

@app.get("/api/admin/agenda")
async def agenda(r: Request):
    require_admin(r)
    today = calendar_now().date()
    days = {today: {}, today+timedelta(days=1): {}}
    for name, st in get_students().items():
        for lesson in st.get("schedule", []):
            if lesson.get("status","planned") != "planned":
                continue
            day = calendar_date(lesson, today)
            if day not in days:
                continue
            times = lesson_minutes(lesson.get("time",""))
            key = (lesson.get("group_id"), lesson.get("time")) if lesson.get("group_id") else (None,name,lesson.get("id"))
            row = days[day].setdefault(key, {
                "start": times[0] if times else 1440,
                "time":lesson.get("time"), "subject":lesson.get("name"),
                "topic":lesson.get("topic"), "zoom":lesson.get("zoom_link"), "members":[]})
            row["members"].append({"name":name,"school_class":st.get("school_class",""),"id":lesson.get("id")})
    return {"offset":TZ_OFFSET, "days":[{"date":d.isoformat(),
            "lessons":sorted(rows.values(), key=lambda l:l["start"])} for d,rows in days.items()]}

def _final(status): return status in ("completed", "cancelled", "transferred")

def _charge_lesson(st):
    """Списание одного проведённого урока: абонемент или долг за разовое."""
    st["lessonsTotal"] = st.get("lessonsTotal", 0) + 1
    sub = st.get("current_sub")
    if sub and sub.get("lessons_left", 0) > 0:
        sub["lessons_left"] -= 1
        if sub["lessons_left"] == 0: retire24(st)
    else:
        st["balance"] = st.get("balance", 0) - st.get("lesson_price", 0)

def _stamp(l):
    l["completed_date"] = today_str()               # старое поле: дата нажатия (dd.mm)
    l["marked_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")


# ── SCHEDULE ──────────────────────────────────────────────────────────────────
class LessonReq(BaseModel):
    student:str; day:str; time:str; subject:str; topic:str=""; color:str="#4a7c59"
    zoom_link:str=""; recurring:bool=False; recurring_weeks:int=4
    group_students:list=[]

@app.post("/api/admin/lesson")
async def add_lesson(req:LessonReq, r:Request):
    require_admin(r)
    s = get_students()
    members = req.group_students if req.group_students else [req.student]
    import uuid, re as _re
    group_id = str(uuid.uuid4())[:8] if len(members) > 1 else None

    def parse_day_to_dates(day_str, recurring, n_weeks):
        """Список пар (текст дня, ISO-дата или None)."""
        base_iso = parse_lesson_date(day_str)
        if not recurring or n_weeks <= 1 or not base_iso:
            return [(day_str, base_iso)]
        base = date.fromisoformat(base_iso)
        months_ru = ["января","февраля","марта","апреля","мая","июня",
                     "июля","августа","сентября","октября","ноября","декабря"]
        days_ru = ["Понедельник","Вторник","Среда","Четверг","Пятница","Суббота","Воскресенье"]
        result = []
        for w in range(n_weeks):
            d = base + timedelta(weeks=w)
            result.append((f"{days_ru[d.weekday()]}, {d.day} {months_ru[d.month-1]}", d.isoformat()))
        return result

    days_list = parse_day_to_dates(req.day, req.recurring, req.recurring_weeks)

    for member in members:
        if member not in s: continue
        st = s[member]; st.setdefault("schedule",[])
        for day_str, iso in days_list:
            lid = max((l.get("id",0) for l in st["schedule"]),default=0)+1
            lesson = {"day":day_str,"time":req.time,"name":req.subject,"topic":req.topic,
                       "color":req.color,"zoom_link":req.zoom_link,"status":"planned",
                       "id":lid,"materials":[]}
            if iso: lesson["lesson_date"] = iso   # новый механизм; нет поля = старый
            if group_id:
                lesson["group_id"] = group_id
                lesson["group_members"] = members
            st["schedule"].append(lesson)
        st["next"]={"day":req.day,"time":req.time.split("–")[0].strip(),"name":req.subject,
                    "topic":req.topic,"zoom_link":req.zoom_link}
    save_students(s)
    return {"ok":True,"group_id":group_id,"lessons_created":len(days_list)*len(members)}

@app.patch("/api/admin/lesson/{name}/{lesson_id}/complete")
async def complete_lesson(name:str, lesson_id:int, r:Request,
    action:str=Form("complete"), topic:str=Form(""), materials:str=Form(""),
    grade:int=Form(0), comment:str=Form(""), subject:str=Form(""),
    file:Optional[UploadFile]=File(None),
    transfer_to:str=Form("")):
    require_admin(r)
    if action == "complete": action = "completed"
    s = get_students()
    if name not in s: raise HTTPException(404)
    lesson = next((l for l in s[name].get("schedule",[]) if l.get("id") == lesson_id), None)
    if not lesson: raise HTTPException(404, "Занятие не найдено")

    # ── Защита от повторов ──
    cur = lesson.get("status", "planned")
    if cur == action:
        return {"ok":True, "already":True, "message":"Занятие уже отмечено — повторно ничего не изменено"}
    if cur == "completed":
        return {"ok":True, "already":True, "message":"Занятие уже проведено — отмена проведённого не меняет абонемент. Для правки остатка есть «Скорректировать остаток»"}
    if cur == "transferred":
        return {"ok":True, "already":True, "message":"Занятие уже перенесено"}

    file_url = ""
    if file and file.filename:
        safe = f"lesson_{name.replace(' ','_')}_{lesson_id}_{file.filename}"
        with open(UPLOAD_DIR/safe,"wb") as f_: f_.write(await file.read())
        file_url = f"/static/uploads/{safe}"

    lesson["status"] = action  # completed | cancelled | transferred
    _stamp(lesson)
    if topic: lesson["completed_topic"] = topic
    if materials: lesson["materials"] = materials
    if file_url: lesson["material_file"] = file_url; lesson["material_file_name"] = file.filename if file else ""
    if transfer_to: lesson["transferred_to"] = transfer_to

    if action == "completed":
        add_monthly_lesson()
        _charge_lesson(s[name])
        # Групповое занятие: то же самое занятие (по группе + дню + времени) у остальных участников
        if lesson.get("group_id"):
            gid = lesson["group_id"]
            for other_name, other_st in s.items():
                if other_name == name: continue
                ol = next((l for l in other_st.get("schedule",[])
                           if l.get("group_id")==gid and l.get("status")=="planned"
                           and l.get("day")==lesson.get("day") and l.get("time")==lesson.get("time")), None)
                if ol:
                    ol["status"] = "completed"; _stamp(ol)
                    if topic: ol["completed_topic"] = topic
                    _charge_lesson(other_st)
        # Оценка за занятие
        if grade and grade in (2,3,4,5):
            s[name].setdefault("grades",[])
            s[name]["grades"].insert(0,{"iso":day24(),"d":today_str(),"s":subject or "Занятие","t":topic or "Урок",
                                        "tp":"Занятие","g":grade,"c":comment})
            g = s[name]["grades"]
            s[name]["avgGrade"]=round(sum(x["g"] for x in g[:10])/min(len(g),10),1)
    # cancelled / transferred: абонемент, баланс и счётчики НЕ меняются
    save_students(s); return {"ok":True, "file_url": file_url}

# Перенос занятия
@app.patch("/api/admin/lesson/{name}/{lesson_id}/transfer")
async def transfer_lesson(name:str, lesson_id:int, data:dict, r:Request):
    require_admin(r)
    s = get_students()
    if name not in s: raise HTTPException(404)
    new_day = data.get("new_day",""); new_time = data.get("new_time","")
    for l in s[name].get("schedule",[]):
        if l.get("id") == lesson_id:
            if l.get("status","planned") != "planned":
                return {"ok":True, "already":True, "message":"Занятие уже обработано"}
            l["status"] = "transferred"
            l["transferred_to"] = f"{new_day} {new_time}".strip()
            _stamp(l)
            new_id = max((x.get("id",0) for x in s[name]["schedule"]),default=0)+1
            new_lesson = dict(l)
            for k in ("transferred_to","completed_date","marked_at","completed_topic","materials_done"):
                new_lesson.pop(k, None)
            new_lesson["id"] = new_id; new_lesson["day"] = new_day or l["day"]
            new_lesson["time"] = new_time or l["time"]; new_lesson["status"] = "planned"
            if new_day:
                iso = parse_lesson_date(new_day)
                if iso: new_lesson["lesson_date"] = iso
                else: new_lesson.pop("lesson_date", None)   # не распознали — старый механизм
            s[name]["schedule"].append(new_lesson)
            break
    save_students(s); return {"ok":True}

# Удалить оценку
@app.delete("/api/admin/grade/{name}/{grade_index}")
async def delete_grade(name:str, grade_index:int, r:Request):
    require_admin(r)
    s = get_students()
    if name not in s: raise HTTPException(404)
    grades = s[name].get("grades",[])
    if 0 <= grade_index < len(grades):
        grades.pop(grade_index)
        if grades: s[name]["avgGrade"]=round(sum(x["g"] for x in grades[:10])/min(len(grades),10),1)
        else: s[name]["avgGrade"]=0
    save_students(s); return {"ok":True}

# Расширенная статистика по ученику
@app.get("/api/admin/student-stats/{name}")
async def student_stats(name:str, r:Request):
    require_admin(r)
    s = get_students()
    if name not in s: raise HTTPException(404)
    st = s[name]
    schedule = st.get("schedule",[])
    completed = [l for l in schedule if l.get("status")=="completed"]
    cancelled  = [l for l in schedule if l.get("status")=="cancelled"]
    transferred= [l for l in schedule if l.get("status")=="transferred"]
    tasks_done = [t for t in st.get("tasks",[]) if t.get("status")=="done"]
    tasks_active=[t for t in st.get("tasks",[]) if t.get("status")=="active"]
    tasks_review=[t for t in st.get("tasks",[]) if t.get("status")=="review"]
    grades = st.get("grades",[])
    return {
        "name": name,
        "lessons_completed": len(completed),
        "lessons_cancelled":  len(cancelled),
        "lessons_transferred":len(transferred),
        "tasks_done":   len(tasks_done),
        "tasks_active": len(tasks_active),
        "tasks_review": len(tasks_review),
        "avg_grade":    st.get("avgGrade",0),
        "grades":       grades,
        "recent_completed": completed[-5:],
        "payments":     st.get("payments",[])[:5],
        "current_sub":  st.get("current_sub"),
        "balance":      st.get("balance",0),
    }

# Генератор занятий на 4 недели вперёд по конкретному занятию (со следующей недели)
@app.post("/api/admin/generate-schedule/{name}")
async def generate_schedule(name:str, r:Request):
    require_admin(r)
    import datetime as dt_mod
    s = get_students()
    if name not in s: raise HTTPException(404)
    st = s[name]
    try: body = await r.json()
    except: body = {}
    lesson_id = body.get("lesson_id")
    lesson = next((l for l in st.get("schedule",[]) if l.get("id")==lesson_id), None) if lesson_id else None
    if not lesson: return {"ok":True,"generated":0,"error":"Занятие не найдено"}
    days_ru = {"пн":0,"вт":1,"ср":2,"чт":3,"пт":4,"сб":5,"вс":6,
               "понедельник":0,"вторник":1,"среда":2,"четверг":3,"пятница":4,"суббота":5,"воскресенье":6}
    day_lower = lesson.get("day","").lower()
    day_num = next((v for k,v in days_ru.items() if day_lower.startswith(k)), None)
    if day_num is None: return {"ok":True,"generated":0,"error":"Не определён день недели"}
    time_ = lesson.get("time","")
    existing_keys = {(l.get("day",""),l.get("time","")) for l in st.get("schedule",[])}
    today = calendar_now().date()
    # Всегда начинаем со СЛЕДУЮЩЕЙ недели
    days_to_day = (day_num - today.weekday()) % 7
    start_offset = days_to_day + 7  # +7 гарантирует следующую неделю
    generated = 0
    max_id = max((l.get("id",0) for l in st.get("schedule",[])),default=0)
    abbrs = ["Пн","Вт","Ср","Чт","Пт","Сб","Вс"]
    for week in range(4):
        target = today + dt_mod.timedelta(days=start_offset + week*7)
        day_label = f"{abbrs[day_num]}, {target.strftime('%d.%m')}"
        key = (day_label, time_)
        if key not in existing_keys:
            max_id += 1
            st["schedule"].append({"id":max_id,"day":day_label,"lesson_date":target.isoformat(),"time":time_,
                "name":lesson.get("name",""),"topic":lesson.get("topic",""),
                "color":lesson.get("color","#4a7c59"),"zoom_link":lesson.get("zoom_link",""),
                "status":"planned","materials":[]})
            existing_keys.add(key)
            generated += 1
    save_students(s)
    return {"ok":True,"generated":generated}

# ── MESSAGES ──────────────────────────────────────────────────────────────────
class MsgReq(BaseModel): student:str; text:str; zoom_link:str=""

@app.post("/api/admin/message")
async def send_message(req:MsgReq, r:Request):
    require_admin(r)
    s = get_students()
    if req.student not in s: raise HTTPException(404)
    s[req.student].setdefault("messages",[])
    text = req.text
    if req.zoom_link: text += f"\n🔗 [Ссылка на Zoom]({req.zoom_link})"
    s[req.student]["messages"].append({"f":"tutor","text":text,"time":now_time(),"zoom_link":req.zoom_link})
    save_students(s); return {"ok":True}

# Сообщение с файлом от репетитора
@app.post("/api/admin/message-with-file")
async def send_message_with_file(r:Request,
    student:str=Form(...), text:str=Form(""), zoom_link:str=Form(""),
    file:Optional[UploadFile]=File(None)):
    require_admin(r)
    s = get_students()
    if student not in s: raise HTTPException(404)
    s[student].setdefault("messages",[])
    file_url = ""; file_name = ""
    if file and file.filename:
        safe = f"msg_{student.replace(' ','_')}_{now_time().replace(':','')}_{file.filename}"
        with open(UPLOAD_DIR/safe,"wb") as f_: f_.write(await file.read())
        file_url = f"/static/uploads/{safe}"; file_name = file.filename
    msg_text = text
    if zoom_link: msg_text += f"\n🔗 [Ссылка на Zoom]({zoom_link})"
    s[student]["messages"].append({"f":"tutor","text":msg_text,"time":now_time(),
        "zoom_link":zoom_link,"file_url":file_url,"file_name":file_name})
    save_students(s); return {"ok":True}

# Сообщение с файлом от ученика
@app.post("/api/student/{name}/message-with-file")
async def student_message_with_file(name:str,
    text:str=Form(""), file:Optional[UploadFile]=File(None)):
    s = get_students()
    if name not in s: raise HTTPException(404)
    file_url = ""; file_name = ""
    if file and file.filename:
        safe = f"msg_{name.replace(' ','_')}_{now_time().replace(':','')}_{file.filename}"
        with open(UPLOAD_DIR/safe,"wb") as f_: f_.write(await file.read())
        file_url = f"/static/uploads/{safe}"; file_name = file.filename
    s[name].setdefault("messages",[])
    s[name]["messages"].append({"f":"student","text":text,"time":now_time(),
        "file_url":file_url,"file_name":file_name})
    save_students(s)
    # Уведомление репетитору если есть файл
    if ADMIN_ID and tg_app_ref and file_url:
        try:
            await tg_app_ref.bot.send_message(ADMIN_ID,
                f"📎 *{name}* прислал файл в сообщении: {file_name}", parse_mode="Markdown")
        except: pass
    return {"ok":True}

@app.post("/api/student/{name}/message")
async def student_message(name:str, req:dict):
    s = get_students()
    if name not in s: raise HTTPException(404)
    s[name].setdefault("messages",[])
    s[name]["messages"].append({"f":"student","text":req.get("text",""),"time":now_time()})
    save_students(s); return {"ok":True}


# ── PROGRESS ──────────────────────────────────────────────────────────────────
class ProgressReq(BaseModel): student:str; topic:str; value:int

@app.post("/api/admin/progress")
async def update_progress(req:ProgressReq, r:Request):
    require_admin(r)
    s = get_students()
    if req.student not in s: raise HTTPException(404)
    st = s[req.student]; st.setdefault("progress",[])
    found = False
    for p in st["progress"]:
        if p["t"]==req.topic: p["p"]=max(0,min(100,req.value)); found=True; break
    if not found: st["progress"].append({"t":req.topic,"p":max(0,min(100,req.value))})
    save_students(s); return {"ok":True}

# ── PROGRAMS ──────────────────────────────────────────────────────────────────
@app.get("/api/programs")
async def get_programs_api(): return get_programs()

@app.post("/api/admin/programs")
async def add_program(data:dict, r:Request):
    require_admin(r)
    progs = get_programs(); name=data.get("name","").strip()
    if not name: raise HTTPException(400)
    progs[name]=data.get("topics",[]); save_json(PROGRAMS_FILE,progs); return {"ok":True}

# ── KNOWLEDGE ─────────────────────────────────────────────────────────────────
@app.get("/api/knowledge")
async def knowledge_list(r:Request,subject:str="", student:str="", program:str=""):
    owner=identity(r)
    items=get_knowledge()
    if owner:
        program=get_students().get(owner,{}).get("program","")
        items=[dict(x,codeword=bool(x.get("codeword"))) for x in items if not x.get("program") or x["program"]==program]
    if subject: items=[i for i in items if i.get("subject","").lower()==subject.lower()]
    # Фильтр по программе: показываем материалы без программы (для всех) или совпадающие
    if program: items=[i for i in items if not i.get("program") or i.get("program")==program]
    return items

@app.post("/api/admin/knowledge")
async def add_knowledge(r:Request,
    title:str=Form(...), subject:str=Form(...), kind:str=Form(...),
    content:str=Form(""), program:str=Form(""),
    codeword:str=Form(""),
    file:Optional[UploadFile]=File(None)):
    require_admin(r)
    items=get_knowledge()
    if kind=="folder":
        content=content.strip()
        u=urlsplit(content)
        if u.scheme!="https" or u.hostname not in ("disk.yandex.ru","disk.yandex.com","disk.yandex.kz","disk.yandex.by","yadi.sk","disk.360.yandex.ru") or not u.path.startswith(("/d/","/i/","/public/")) or u.username:
            raise HTTPException(400,"Вставьте публичную ссылку Яндекс Диска вида https://disk.yandex.ru/d/…")
    item={"id":uid(),"title":title,"subject":subject,"kind":kind,
          "content":content,"program":program,"codeword":codeword,
          "date":today_str(),"file_url":""}
    if file and file.filename:
        safe=f"{len(items)+1}_{file.filename}"
        with open(UPLOAD_DIR/safe,"wb") as f_: f_.write(await file.read())
        item["file_url"]=f"/static/uploads/{safe}"; item["file_name"]=file.filename
    items.insert(0,item); save_knowledge(items); return {"ok":True}

@app.delete("/api/admin/knowledge/{item_id}")
async def delete_knowledge(item_id:int, r:Request):
    require_admin(r)
    items=[i for i in get_knowledge() if i["id"]!=item_id]
    save_knowledge(items); return {"ok":True}

# Ученик вводит кодовое слово и отмечает материал как изученный
@app.post("/api/student/{name}/knowledge/{item_id}/complete")
async def complete_knowledge(name:str, item_id:int, req:dict):
    s = get_students()
    if name not in s: raise HTTPException(404)
    items = get_knowledge()
    item = next((i for i in items if i["id"]==item_id), None)
    if not item: raise HTTPException(404)
    codeword = item.get("codeword","")
    if codeword and req.get("codeword","").strip().lower() != codeword.strip().lower():
        raise HTTPException(400, "Неверное кодовое слово")
    # Помечаем в профиле ученика
    st = s[name]
    st.setdefault("completed_materials",[])
    if item_id not in st["completed_materials"]:
        st["completed_materials"].append(item_id)
        st.setdefault("studied",{})[str(item_id)]=day24()
    save_students(s)
    return {"ok":True}


# ── STUDENT ACTIVITY (for tutor card) ─────────────────────────────────────────
@app.get("/api/admin/student-activity/{name}")
async def student_activity(name:str, r:Request):
    require_admin(r)
    s=get_students()
    if name not in s: raise HTTPException(404)
    st=s[name]
    tasks_active   = [t for t in st.get("tasks",[]) if t.get("status")=="active"]
    tasks_review   = [t for t in st.get("tasks",[]) if t.get("status")=="review"]
    tasks_done     = [t for t in st.get("tasks",[]) if t.get("status")=="done"]
    recent_lessons = [l for l in st.get("schedule",[]) if l.get("status")=="completed"][-5:]
    recent_payments= st.get("payments",[])[:5]
    recent_msgs    = st.get("messages",[])[-5:]
    return {
        "name":name, "color":st.get("color","#4a7c59"),
        "current_sub":st.get("current_sub"),
        "balance":st.get("balance",0),
        "tasks_active":tasks_active, "tasks_review":tasks_review, "tasks_done_count":len(tasks_done),
        "recent_lessons":recent_lessons, "recent_payments":recent_payments, "recent_msgs":recent_msgs
    }

# ── MORNING NOTIFICATIONS ─────────────────────────────────────────────────────
def get_today_label():
    days=["понедельник","вторник","среда","четверг","пятница","суббота","воскресенье"]
    return days[datetime.now().weekday()]

def parse_lesson_time(day_str: str, time_str: str) -> datetime | None:
    """Парсит дату и время занятия, возвращает datetime или None"""
    import datetime as dt_mod
    months = {
        'янв':1,'фев':2,'мар':3,'апр':4,'май':5,'июн':6,
        'июл':7,'авг':8,'сен':9,'окт':10,'ноя':11,'дек':12,
        'января':1,'февраля':2,'марта':3,'апреля':4,'мая':5,'июня':6,
        'июля':7,'августа':8,'сентября':9,'октября':10,'ноября':11,'декабря':12
    }
    try:
        # Извлекаем время начала (берём первое HH:MM)
        tm = re.search(r'(\d{1,2}):(\d{2})', time_str)
        if not tm: return None
        hour, minute = int(tm.group(1)), int(tm.group(2))

        # Формат "Пн, 22.04" или "Ср, 22.04.2026"
        m1 = re.search(r'(\d{1,2})\.(\d{1,2})(?:\.(\d{4}))?', day_str)
        if m1:
            d, mo = int(m1.group(1)), int(m1.group(2))
            y = int(m1.group(3)) if m1.group(3) else datetime.now().year
            return datetime(y, mo, d, hour, minute)

        # Формат "Понедельник, 22 апреля" или "Пн, 22 апреля"
        m2 = re.search(r'(\d{1,2})\s+(\S+)', day_str)
        if m2:
            d = int(m2.group(1))
            mon_name = m2.group(2).lower().rstrip('.,')
            mo = months.get(mon_name)
            if mo:
                y = datetime.now().year
                return datetime(y, mo, d, hour, minute)
    except: pass
    return None

async def send_morning_notifications(bot):
    """Утренняя сводка для репетитора"""
    today=get_today_label(); s=get_students(); found=[]
    for name,st in s.items():
        for l in st.get("schedule",[]):
            if l.get("status","planned")=="planned" and today in l.get("day","").lower():
                found.append((name,st,l))
    if ADMIN_ID:
        if not found:
            try: await bot.send_message(ADMIN_ID,"📅 Сегодня занятий нет.")
            except: pass
        else:
            lines=[f"☀️ *Занятия сегодня ({today_str()}):*\n"]
            for name,st,l in found:
                sub=st.get("current_sub"); bal=st.get("balance",0)
                sub_str=f"📦 {sub['lessons_left']} ур." if sub else "⚠️ нет абон."
                fin_str="✅" if bal>=0 else f"⚠️ долг {-bal:.0f}₽"
                lines.append(f"• *{name}* — {l['name']} · {l['time']}\n  {sub_str} · {fin_str}")
            try: await bot.send_message(ADMIN_ID,"\n".join(lines),parse_mode="Markdown")
            except Exception as e: print(e)

async def send_lesson_reminder(bot, minutes_before: int):
    """Отправляет напоминание за N минут до занятия"""
    now_local = datetime.utcnow() + __import__('datetime').timedelta(hours=TZ_OFFSET)
    s = get_students()
    for name, st in s.items():
        for l in st.get("schedule", []):
            if l.get("status","planned") != "planned": continue
            lesson_dt = parse_lesson_time(l.get("day",""), l.get("time",""))
            if not lesson_dt: continue
            diff = (lesson_dt - now_local).total_seconds() / 60
            # Попадаем в окно ±3 минуты от нужного момента
            if not (minutes_before - 3 <= diff <= minutes_before + 3): continue

            zoom_link = l.get("zoom_link","")
            with_zoom = minutes_before <= 30  # За 20 мин — со ссылкой

            # Репетитору
            if ADMIN_ID:
                zoom_str = f"\n🔗 {zoom_link}" if zoom_link and with_zoom else ""
                try:
                    await bot.send_message(ADMIN_ID,
                        f"{'🔔' if with_zoom else '⏰'} Через {minutes_before} мин занятие!\n"
                        f"*{name}* — {l['name']}\n🕐 {l['time']}{zoom_str}",
                        parse_mode="Markdown")
                except Exception as e: print(f"Reminder to admin: {e}")

            # Ученику
            tg_id = st.get("tg_id")
            if tg_id:
                zoom_str = f"\n🔗 [Войти в Zoom]({zoom_link})" if zoom_link and with_zoom else ""
                try:
                    await bot.send_message(tg_id,
                        f"{'🔔' if with_zoom else '⏰'} Привет, {name.split()[0]}!\n"
                        f"Через {minutes_before} {'минут' if minutes_before < 60 else 'часа'} занятие:\n"
                        f"*{l['name']}*\n🕐 {l['time']}{zoom_str}",
                        parse_mode="Markdown")
                except Exception as e: print(f"Reminder to student {name}: {e}")

async def notification_scheduler(bot):
    """Планировщик: утренняя сводка + напоминания за 3ч и 20 мин"""
    sent_morning = None
    sent_3h: set = set()   # ключи отправленных напоминаний за 3ч
    sent_20m: set = set()  # ключи отправленных напоминаний за 20 мин

    while True:
        now_utc = datetime.utcnow()
        now_local = now_utc + __import__('datetime').timedelta(hours=TZ_OFFSET)
        local_hour = now_local.hour
        today = now_utc.date()

        # Утренняя сводка
        if local_hour == NOTIFY_HOUR and sent_morning != today:
            sent_morning = today
            await send_morning_notifications(bot)

        # Напоминание за 3 часа (без Zoom)
        await send_lesson_reminder(bot, 180)

        # Напоминание за 20 минут (со Zoom)
        await send_lesson_reminder(bot, 20)

        # Сброс ключей в полночь
        if local_hour == 0:
            sent_3h.clear(); sent_20m.clear()

        await asyncio.sleep(60)


# ── TELEGRAM BOT ──────────────────────────────────────────────────────────────
def is_admin(u): return u.effective_user.id == ADMIN_ID

async def tg_start(update:Update, ctx:ContextTypes.DEFAULT_TYPE):
    uid=update.effective_user.id
    if uid==ADMIN_ID:
        await update.message.reply_text(
            "👋 Привет, Илья!\n\n"
            "/ученики · /добавить Имя; пароль; Программа\n"
            "/задание Имя; Предмет; Текст; Срок\n"
            "/оценка Имя; Предмет; Тема; Оценка; Комм.\n"
            "/занятие Имя; День; Время; Предмет; Тема; ZoomСсылка\n"
            "/провести Имя · /отменить Имя\n"
            "/абонемент Имя; Уроков; Цена\n"
            "/оплата Имя; Сумма; Комм.\n"
            "/финансы · /долги\n"
            "/прогресс Имя; Тема; %\n"
            "/сообщение Имя; Текст\n"
            "/кабинет Имя · /уведомления"
        )
    else:
        chats=get_tg_chats(); name=chats.get(str(uid))
        if name: await update.message.reply_text(f"👋 Привет, {name.split()[0]}! Буду присылать напоминания.")
        else: await update.message.reply_text("👋 Напиши своё имя точно как у репетитора:\nНапример: `Аня Иванова`",parse_mode="Markdown")

async def tg_text(update:Update, ctx:ContextTypes.DEFAULT_TYPE):
    uid=update.effective_user.id
    if uid==ADMIN_ID: return
    name=update.message.text.strip(); s=get_students()
    if name in s:
        chats=get_tg_chats(); chats[str(uid)]=name; save_tg_chats(chats)
        s[name]["tg_id"]=uid; save_students(s)
        await update.message.reply_text(f"✅ {name.split()[0]}, готово! Буду присылать напоминания о занятиях 🎓")
    else: await update.message.reply_text("❌ Имя не найдено. Уточни у репетитора.")

async def tg_students(update:Update, ctx:ContextTypes.DEFAULT_TYPE):
    if not is_admin(update): return
    s=get_students()
    if not s: await update.message.reply_text("Учеников нет."); return
    lines=["📋 *Ученики:*\n"]
    for name,st in s.items():
        active=sum(1 for t in st.get("tasks",[]) if t.get("status")=="active")
        review=sum(1 for t in st.get("tasks",[]) if t.get("status")=="review")
        sub=st.get("current_sub"); bal=st.get("balance",0)
        sub_str=f"📦 {sub['lessons_left']}/{sub['lessons_total']}" if sub else "нет абон."
        bal_str="✅" if bal>=0 else f"⚠️ {-bal:.0f}₽"
        lines.append(f"• *{name}* | {sub_str} | {bal_str} | акт:{active} пров:{review}")
    await update.message.reply_text("\n".join(lines),parse_mode="Markdown")

async def tg_add(update:Update, ctx:ContextTypes.DEFAULT_TYPE):
    if not is_admin(update): return
    parts=[p.strip() for p in " ".join(ctx.args).split(";")]
    name=parts[0] if parts else ""; pw=parts[1] if len(parts)>1 else "1234"; prog=parts[2] if len(parts)>2 else "Индивидуальная"
    if not name: await update.message.reply_text("⚠️ `/добавить Имя; пароль; Программа`",parse_mode="Markdown"); return
    s=get_students()
    if name in s: await update.message.reply_text(f"❌ «{name}» уже есть"); return
    topics=get_programs().get(prog,[])
    s[name]=empty_student(name,pw,"#4a7c59",prog,prog,topics,0,0,8)
    save_students(s)
    await update.message.reply_text(f"✅ *{name}* добавлен!\nПрограмма: {prog}\nПароль: `{pw}`",parse_mode="Markdown")

async def tg_task(update:Update, ctx:ContextTypes.DEFAULT_TYPE):
    if not is_admin(update): return
    parts=[p.strip() for p in " ".join(ctx.args).split(";")]
    if len(parts)<3: await update.message.reply_text("⚠️ `/задание Имя; Предмет; Текст; Срок`",parse_mode="Markdown"); return
    name,subj,title=parts[0],parts[1],parts[2]; due=parts[3] if len(parts)>3 else str(date.today())
    s=get_students()
    if name not in s: await update.message.reply_text(f"❌ «{name}» не найден"); return
    st=s[name]; st.setdefault("tasks",[])
    tid=max((t["id"] for t in st["tasks"]),default=0)+1
    st["tasks"].append({"issued":day24(),"id":tid,"title":title,"subj":subj,"due":due,"status":"active","pri":"normal","photo_url":"","answer_url":"","answer_date":""})
    save_students(s)
    await update.message.reply_text(f"✅ Задание *{name}*\n{subj}: {title}\nдо {due}",parse_mode="Markdown")

async def tg_grade(update:Update, ctx:ContextTypes.DEFAULT_TYPE):
    if not is_admin(update): return
    parts=[p.strip() for p in " ".join(ctx.args).split(";")]
    if len(parts)<4: await update.message.reply_text("⚠️ `/оценка Имя; Предмет; Тема; Оценка; Комм.`",parse_mode="Markdown"); return
    name,subj,topic,g_str=parts[0],parts[1],parts[2],parts[3]; comment=parts[4] if len(parts)>4 else ""
    try: g=int(g_str); assert g in(2,3,4,5)
    except: await update.message.reply_text("❌ Оценка: 2–5"); return
    s=get_students()
    if name not in s: await update.message.reply_text(f"❌ «{name}» не найден"); return
    st=s[name]; st.setdefault("grades",[])
    st["grades"].insert(0,{"iso":day24(),"d":today_str(),"s":subj,"t":topic,"tp":"Оценка","g":g,"c":comment})
    st["avgGrade"]=round(sum(x["g"] for x in st["grades"][:10])/min(len(st["grades"]),10),1)
    save_students(s)
    await update.message.reply_text(f"{['🔴','🟠','🟡','🟢'][g-2]} *{g}* — *{name}*\n{subj}: {topic}",parse_mode="Markdown")

async def tg_lesson(update:Update, ctx:ContextTypes.DEFAULT_TYPE):
    if not is_admin(update): return
    parts=[p.strip() for p in " ".join(ctx.args).split(";")]
    if len(parts)<4: await update.message.reply_text("⚠️ `/занятие Имя; День; Время; Предмет; Тема; ZoomСсылка`",parse_mode="Markdown"); return
    name,day,time_,subj=parts[0],parts[1],parts[2],parts[3]
    topic=parts[4] if len(parts)>4 else ""; zoom=parts[5] if len(parts)>5 else ""
    s=get_students()
    if name not in s: await update.message.reply_text(f"❌ «{name}» не найден"); return
    st=s[name]; st.setdefault("schedule",[])
    lid=len(st["schedule"])+1
    st["schedule"].append({"id":lid,"day":day,"time":time_,"name":subj,"topic":topic,"color":"#4a7c59","zoom_link":zoom,"status":"planned","materials":[]})
    st["next"]={"day":day,"time":time_.split("–")[0].strip(),"name":subj,"topic":topic,"zoom_link":zoom}
    save_students(s)
    await update.message.reply_text(f"📅 *{name}*\n{day} · {time_}\n{subj}: {topic}",parse_mode="Markdown")

async def tg_conduct(update:Update, ctx:ContextTypes.DEFAULT_TYPE):
    if not is_admin(update): return
    name=" ".join(ctx.args); s=get_students()
    if name not in s: await update.message.reply_text(f"❌ «{name}» не найден"); return
    st=s[name]; sub=st.get("current_sub")
    if sub and sub.get("lessons_left",0)>0:
        sub["lessons_left"]-=1
        msg=f"✅ Урок проведён!\n*{name}*\n{sub['lessons_left']}/{sub['lessons_total']} ур. осталось"
        if sub["lessons_left"]==0: retire24(st); msg+="\n⚠️ *Абонемент закончился!*"
    else:
        price=st.get("lesson_price",0); st["balance"]=st.get("balance",0)-price
        bal=st["balance"]; msg=f"✅ Разовый урок — *{name}*\n{'Долг: '+str(-bal)+'₽' if bal<0 else '✅'}"
    st["lessonsTotal"]=st.get("lessonsTotal",0)+1; add_monthly_lesson(); save_students(s)
    await update.message.reply_text(msg,parse_mode="Markdown")

async def tg_cancel(update:Update, ctx:ContextTypes.DEFAULT_TYPE):
    if not is_admin(update): return
    name=" ".join(ctx.args); s=get_students()
    if name not in s: await update.message.reply_text(f"❌ «{name}» не найден"); return
    st=s[name]; sub=st.get("current_sub")
    if sub: sub["lessons_left"]=min(sub["lessons_left"]+1,sub["lessons_total"]); msg=f"↩️ Урок возвращён в абонемент. Осталось: {sub['lessons_left']}"
    else: price=st.get("lesson_price",0); st["balance"]=st.get("balance",0)+price; msg=f"↩️ Урок отменён"
    st["lessonsTotal"]=max(0,st.get("lessonsTotal",0)-1); save_students(s)
    await update.message.reply_text(f"*{name}*: {msg}",parse_mode="Markdown")

async def tg_subscription(update:Update, ctx:ContextTypes.DEFAULT_TYPE):
    if not is_admin(update): return
    parts=[p.strip() for p in " ".join(ctx.args).split(";")]
    name=parts[0]
    try: lessons=int(parts[1]) if len(parts)>1 else 8
    except: lessons=8
    try: price=float(parts[2]) if len(parts)>2 else 0
    except: price=0
    s=get_students()
    if name not in s: await update.message.reply_text(f"❌ «{name}» не найден"); return
    st=s[name]
    st["current_sub"]={"type":"subscription","lessons_total":lessons,"lessons_left":lessons,"price":price,"paid":price>0,"date":today_str(),"note":""}
    if price>0:
        st.setdefault("payments",[])
        st["payments"].insert(0,{"date":today_str(),"type":"Абонемент","amount":price,"lessons":lessons,"paid":True,"note":""})
        add_monthly_revenue(price)
    save_students(s)
    await update.message.reply_text(f"📦 *{name}*: {lessons} ур. · {price:.0f}₽",parse_mode="Markdown")

async def tg_payment(update:Update, ctx:ContextTypes.DEFAULT_TYPE):
    if not is_admin(update): return
    parts=[p.strip() for p in " ".join(ctx.args).split(";")]
    if len(parts)<2: await update.message.reply_text("⚠️ `/оплата Имя; Сумма; Комм.`",parse_mode="Markdown"); return
    name=parts[0]
    try: amount=float(parts[1])
    except: await update.message.reply_text("❌ Сумма — число"); return
    note=parts[2] if len(parts)>2 else ""
    s=get_students()
    if name not in s: await update.message.reply_text(f"❌ «{name}» не найден"); return
    st=s[name]; st.setdefault("payments",[])
    st["payments"].insert(0,{"date":today_str(),"type":"Оплата","amount":amount,"paid":True,"note":note})
    st["balance"]=st.get("balance",0)+amount; add_monthly_revenue(amount); save_students(s)
    bal=st["balance"]
    await update.message.reply_text(f"💰 *{name}*: +{amount:.0f}₽\n{'Долг: '+str(-bal)+'₽' if bal<0 else '✅'}",parse_mode="Markdown")

async def tg_finance(update:Update, ctx:ContextTypes.DEFAULT_TYPE):
    if not is_admin(update): return
    s=get_students(); f=get_finance(); mk=month_key()
    md=f["monthly"].get(mk,{"revenue":0,"lessons":0})
    total_debt=sum(-st.get("balance",0) for st in s.values() if st.get("balance",0)<0)
    lines=[f"💰 *Финансы {datetime.now().strftime('%B')}*\n",
           f"Выручка: *{md['revenue']:.0f}₽*",f"Уроков: *{md['lessons']}*",f"Долги: *{total_debt:.0f}₽*"]
    subs=[n for n,st in s.items() if st.get("current_sub")]
    if subs:
        lines.append("\n📦 Абонементы:")
        for n in subs:
            sub=s[n]["current_sub"]; lines.append(f"  • {n}: {sub['lessons_left']}/{sub['lessons_total']}")
    await update.message.reply_text("\n".join(lines),parse_mode="Markdown")

async def tg_debts(update:Update, ctx:ContextTypes.DEFAULT_TYPE):
    if not is_admin(update): return
    s=get_students()
    debtors=[(n,st) for n,st in s.items() if st.get("balance",0)<0]
    if not debtors: await update.message.reply_text("✅ Долгов нет!"); return
    lines=["⚠️ *Должники:*\n"]+[f"• *{n}*: {-st['balance']:.0f}₽" for n,st in debtors]
    await update.message.reply_text("\n".join(lines),parse_mode="Markdown")

async def tg_message_cmd(update:Update, ctx:ContextTypes.DEFAULT_TYPE):
    if not is_admin(update): return
    parts=[p.strip() for p in " ".join(ctx.args).split(";",1)]
    if len(parts)<2: await update.message.reply_text("⚠️ `/сообщение Имя; Текст`",parse_mode="Markdown"); return
    name,text=parts[0],parts[1]; s=get_students()
    if name not in s: await update.message.reply_text(f"❌ «{name}» не найден"); return
    s[name].setdefault("messages",[])
    s[name]["messages"].append({"f":"tutor","text":text,"time":now_time()})
    save_students(s)
    await update.message.reply_text(f"💬 Отправлено *{name}*",parse_mode="Markdown")

async def tg_progress_cmd(update:Update, ctx:ContextTypes.DEFAULT_TYPE):
    if not is_admin(update): return
    parts=[p.strip() for p in " ".join(ctx.args).split(";")]
    if len(parts)<3: await update.message.reply_text("⚠️ `/прогресс Имя; Тема; %`",parse_mode="Markdown"); return
    name,topic=parts[0],parts[1]
    try: pct=max(0,min(100,int(parts[2])))
    except: await update.message.reply_text("❌ Процент — число"); return
    s=get_students()
    if name not in s: await update.message.reply_text(f"❌ «{name}» не найден"); return
    st=s[name]; st.setdefault("progress",[])
    found=False
    for p in st["progress"]:
        if p["t"]==topic: p["p"]=pct; found=True; break
    if not found: st["progress"].append({"t":topic,"p":pct})
    save_students(s)
    await update.message.reply_text(f"📈 *{name}* — {topic}: {pct}%",parse_mode="Markdown")

async def tg_cabinet_cmd(update:Update, ctx:ContextTypes.DEFAULT_TYPE):
    if not is_admin(update): return
    name=" ".join(ctx.args); s=get_students()
    if name not in s: await update.message.reply_text(f"❌ «{name}» не найден"); return
    st=s[name]
    active=sum(1 for t in st.get("tasks",[]) if t.get("status")=="active")
    review=sum(1 for t in st.get("tasks",[]) if t.get("status")=="review")
    sub=st.get("current_sub"); bal=st.get("balance",0)
    lines=[f"📊 *{name}*\n",f"Программа: {st.get('program','')}",f"Занятий: {st.get('lessonsTotal',0)} | Ср.оценка: {st.get('avgGrade',0)}",f"Задания: {active} акт. / {review} на пров."]
    if sub: lines.append(f"📦 Абонемент: {sub['lessons_left']}/{sub['lessons_total']}")
    lines.append(f"Баланс: {'долг '+str(-bal)+'₽' if bal<0 else str(bal)+'₽'}")
    await update.message.reply_text("\n".join(lines),parse_mode="Markdown")

async def tg_notify_cmd(update:Update, ctx:ContextTypes.DEFAULT_TYPE):
    if not is_admin(update): return
    await send_morning_notifications(ctx.bot)
    await update.message.reply_text("✅ Уведомления отправлены")

# ── BOT START ─────────────────────────────────────────────────────────────────
tg_app_obj = None  # глобальный объект приложения бота

def build_bot_app():
    """Собирает приложение бота без запуска"""
    if not TG_AVAILABLE or BOT_TOKEN=="ВСТАВЬ_ТОКЕН_СЮДА" or ADMIN_ID==0:
        return None
    global tg_app_ref
    tg = ApplicationBuilder().token(BOT_TOKEN).build()
    tg_app_ref = tg
    tg.add_handler(CommandHandler("start",        tg_start))
    tg.add_handler(CommandHandler("ученики",      tg_students))
    tg.add_handler(CommandHandler("добавить",     tg_add))
    tg.add_handler(CommandHandler("задание",      tg_task))
    tg.add_handler(CommandHandler("оценка",       tg_grade))
    tg.add_handler(CommandHandler("занятие",      tg_lesson))
    tg.add_handler(CommandHandler("провести",     tg_conduct))
    tg.add_handler(CommandHandler("отменить",     tg_cancel))
    tg.add_handler(CommandHandler("абонемент",    tg_subscription))
    tg.add_handler(CommandHandler("оплата",       tg_payment))
    tg.add_handler(CommandHandler("финансы",      tg_finance))
    tg.add_handler(CommandHandler("долги",        tg_debts))
    tg.add_handler(CommandHandler("сообщение",    tg_message_cmd))
    tg.add_handler(CommandHandler("прогресс",     tg_progress_cmd))
    tg.add_handler(CommandHandler("кабинет",      tg_cabinet_cmd))
    tg.add_handler(CommandHandler("уведомления",  tg_notify_cmd))
    tg.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, tg_text))
    return tg

# ── TASK EDIT / DELETE ────────────────────────────────────────────────────────

@app.patch("/api/admin/task/{name}/{task_id}/edit")
async def edit_task(name: str, task_id: int, data: dict, r: Request):
    """Репетитор редактирует задание: меняет дату, название, предмет"""
    require_admin(r)
    s = get_students()
    if name not in s: raise HTTPException(404)
    for t in s[name].get("tasks", []):
        if t["id"] == task_id:
            if "due" in data: t["due"] = data["due"]
            if "title" in data: t["title"] = data["title"]
            if "subj" in data: t["subj"] = data["subj"]
            if "priority" in data: t["pri"] = data["priority"]
            break
    save_students(s)
    return {"ok": True}

@app.delete("/api/admin/task/{name}/{task_id}")
async def delete_task(name: str, task_id: int, r: Request):
    """Репетитор удаляет задание"""
    require_admin(r)
    s = get_students()
    if name not in s: raise HTTPException(404)
    s[name]["tasks"] = [t for t in s[name].get("tasks", []) if t["id"] != task_id]
    save_students(s)
    return {"ok": True}

# ── TASK FILE ATTACH (PDF + any file) ─────────────────────────────────────────

@app.post("/api/admin/task/{name}/{task_id}/attach")
async def attach_task_file(name: str, task_id: int, r: Request,
    file: Optional[UploadFile] = File(None),
    link: str = Form("")):
    """Прикрепить PDF или любой файл/ссылку к существующему заданию"""
    require_admin(r)
    s = get_students()
    if name not in s: raise HTTPException(404)
    for t in s[name].get("tasks", []):
        if t["id"] == task_id:
            if file and file.filename:
                safe = f"taskfile_{name.replace(' ','_')}_{task_id}_{file.filename}"
                content = await file.read()
                with open(UPLOAD_DIR / safe, "wb") as f_: f_.write(content)
                url = f"/static/uploads/{safe}"
                t.setdefault("files", [])
                t["files"].append({"name": file.filename, "url": url,
                                    "mime": file.content_type or "application/octet-stream"})
                # Также шлём ученику в Telegram
                tg_id = s[name].get("tg_id")
                if tg_id and tg_app_ref:
                    try:
                        await tg_app_ref.bot.send_document(tg_id,
                            open(UPLOAD_DIR / safe, "rb"),
                            caption=f"📎 Файл к заданию: {t.get('title','')}")
                    except: pass
            if link:
                t.setdefault("files", [])
                t["files"].append({"name": link, "url": link, "mime": "link"})
            break
    save_students(s)
    return {"ok": True}

# ── VIDEO LESSONS ──────────────────────────────────────────────────────────────

VIDEOS_FILE = DATA_DIR / "videos.json"
def get_videos(): return load_json(VIDEOS_FILE, [])
def save_videos(d): save_json(VIDEOS_FILE, d)

@app.get("/api/videos")
async def list_videos(subject: str = ""):
    items = get_videos()
    if subject:
        items = [v for v in items if v.get("subject", "") == subject]
    return items

@app.post("/api/admin/videos")
async def add_video(data: dict, r: Request):
    require_admin(r)
    items = get_videos()
    vid = {
        "id": uid(),
        "title": data.get("title", ""),
        "url": data.get("url", ""),   # YouTube ссылка
        "subject": data.get("subject", ""),
        "topic": data.get("topic", ""),
        "description": data.get("description", ""),
        "added": today_str()
    }
    items.insert(0, vid)
    save_videos(items)
    return {"ok": True, "id": vid["id"]}

@app.delete("/api/admin/videos/{video_id}")
async def delete_video(video_id: int, r: Request):
    require_admin(r)
    items = [v for v in get_videos() if v["id"] != video_id]
    save_videos(items)
    return {"ok": True}


# ── TESTS ─────────────────────────────────────────────────────────────────────

TESTS_FILE = DATA_DIR / "tests.json"
def get_tests_db(): return load_json(TESTS_FILE, [])
def save_tests_db(d): save_json(TESTS_FILE, d)
def next_id(lst): return max((i.get("id",0) for i in lst), default=0) + 1 if lst else 1

@app.post("/api/admin/upload-image")
async def upload_image(r: Request, file: UploadFile = File(...)):
    """Загрузить картинку (для вопросов теста и т.д.)"""
    require_admin(r)
    ext=Path(file.filename).suffix.lower()
    if ext not in (".png",".jpg",".jpeg",".gif",".webp"):raise HTTPException(400,"Выберите изображение PNG, JPEG, GIF или WebP")
    safe = f"img_{uid()}{ext}"
    with open(UPLOAD_DIR/safe, "wb") as f_: f_.write(await file.read())
    return {"ok": True, "url": f"/static/uploads/{safe}"}

import secrets, time, random
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit, unquote
from fastapi.responses import JSONResponse

sessions = {}
def revoke(name):
    for key,(who,expiry) in list(sessions.items()):
        if who==name or expiry<time.time(): sessions.pop(key,None)

@app.post("/api/logout")
async def logout24(r:Request):
    sessions.pop(r.headers.get("X-Student",""),None)
    return {"ok": True}

def session_for(name):
    revoke(None)
    key=secrets.token_urlsafe(32)
    sessions[key]=(name,time.time()+86400)
    return key

def identity(r):
    if r.headers.get("X-Admin-Token")==hash_pw(ADMIN_PASSWORD): return None
    name,expires=sessions.get(r.headers.get("X-Student",""),("",0))
    if expires<=time.time(): raise HTTPException(401,"Войдите в кабинет заново")
    return name

@app.middleware("http")
async def check_owner(r:Request, call_next):
    if r.url.path.startswith("/api/student/"):
        try:
            name=identity(r)
            if name and r.url.path.split("/")[3]!=name: raise HTTPException(403,"Нет доступа")
        except HTTPException as e: return JSONResponse({"detail":e.detail},status_code=e.status_code)
    return await call_next(r)

def day24():
    return calendar_now().date().isoformat()

def uid():
    return secrets.randbits(48)+1

def recalc(st):
    grades=st.get("grades",[])[:10]
    st["avgGrade"]=round(sum(g["g"] for g in grades)/len(grades),1) if grades else 0

def retire24(st):
    sub=st.get("current_sub")
    if sub:
        st["last_sub"]=dict(lessons=sub["lessons_total"],price=sub.get("price",0))
        if sub.get("paid") is False:
            sub.setdefault("key",uid())
            st.setdefault("unpaid24",[]).append(sub)
        st["current_sub"]=None

def record_sub(st,sub,when):
    if when>calendar_now().date(): raise HTTPException(400,"Дата оплаты ещё не наступила")
    sub.update(paid=True,paid_on=when.isoformat())
    st.setdefault("payments",[]).insert(0,{"date":when.strftime("%d.%m.%Y"),"type":"Абонемент","amount":sub["price"],"lessons":sub["lessons_total"],"paid":True,"note":sub.get("note","")})
    add_monthly_revenue(sub["price"],when.strftime("%Y-%m"))

@app.post("/api/admin/pay-sub")
async def pay_sub(data:dict,r:Request):
    require_admin(r)
    s=get_students()
    st=s.get(data["student"],{})
    sub=st.get("current_sub")
    if data.get("key") and (not sub or sub.get("key")!=data["key"]):
        sub=next((x for x in st.get("unpaid24",[]) if x.get("key")==data["key"]),None)
    if not sub or sub.get("paid") is not False or sub.get("key")!=data.get("key"):
        raise HTTPException(409,"Проверьте текущий абонемент")
    try: when=date.fromisoformat(data.get("date",""))
    except ValueError: raise HTTPException(400,"Укажите дату оплаты")
    record_sub(st,sub,when)
    if sub in st.get("unpaid24",[]): st["unpaid24"].remove(sub)
    save_students(s)
    return {"ok":True}

@app.put("/api/student/{name}/watched/{vid}")
async def watched(name:str,vid:int,data:dict):
    s=get_students()
    if name not in s or not any(v["id"]==vid for v in get_videos()): raise HTTPException(404)
    marks=s[name].setdefault("watched",{})
    if data.get("value"): marks.setdefault(str(vid),day24())
    else: marks.pop(str(vid),None)
    save_students(s)
    return marks

def assigned(t,name):
    a=t.get("assigned_to")
    return not a or (name in a if isinstance(a,list) else a==name)

def find_test(tid,name=None):
    t=next((t for t in get_tests_db() if t["id"]==tid),None)
    if not t or (name and (t.get("archived") or not assigned(t,name))): raise HTTPException(404,"Тест недоступен")
    return t

def normal(v,kind):
    if kind=="number":
        try:
            d=Decimal(str(v).strip().replace(",",".").replace("−","-"))
            return d if d.is_finite() else None
        except InvalidOperation:return None
    if kind=="multi": return sorted(set(v)) if isinstance(v,list) and all(type(x)==int for x in v) else []
    if kind=="text":return str(v or "").strip()
    return v

def test_fields(data):
    fields={k:data.get(k,"") for k in ("title","subject","description","assigned_to","deadline")}
    fields.update(mode=data.get("mode","exam"),time_limit=int(data.get("time_limit") or 0),
        shuffle=bool(data.get("shuffle")),questions=data.get("questions",[]))
    if fields["deadline"]:
        try: date.fromisoformat(fields["deadline"])
        except ValueError: raise HTTPException(400,"Проверьте срок сдачи")
    if fields["mode"] not in ("practice","exam"):raise HTTPException(400,"Выберите режим")
    if not fields["title"].strip() or not fields["questions"] or fields["time_limit"]<0: raise HTTPException(400,"Проверьте название, время и вопросы")
    for q in fields["questions"]:
        kind=q.get("kind","single")
        v=normal(q.get("correct"),kind)
        if not q["text"].strip() or v is None or v=="" or v==[]: raise HTTPException(400,"Заполните вопрос и правильный ответ")
        if kind in ("single","multi"):
            opts=q["options"]
            if len(opts)<2 or any(type(i)!=int or not 0<=i<len(opts) for i in (v if kind=="multi" else [v])):
                raise HTTPException(400,"Выберите правильный вариант")
    return fields

@app.post("/api/admin/tests")
async def new_test(data:dict,r:Request):
    require_admin(r)
    tests=get_tests_db()
    t=dict(test_fields(data),id=uid(),created=calendar_now().strftime("%d.%m.%Y"))
    save_tests_db([t]+tests)
    return {"id":t["id"]}

@app.put("/api/admin/tests/{tid}")
async def edit_test(tid:int,data:dict,r:Request):
    require_admin(r)
    tests=get_tests_db()
    expire(get_students())
    for t in tests:
        if t["id"]==tid:
            if any(str(tid) in st.get("drafts",{}) for st in get_students().values()):raise HTTPException(409,"Ученик ещё проходит этот тест")
            t.update(test_fields(data))
            save_tests_db(tests)
            return {"ok":True}
    raise HTTPException(404)

@app.delete("/api/admin/tests/{tid}")
async def archive_test(tid:int,r:Request):
    require_admin(r)
    tests=get_tests_db()
    records=get_students()
    expire(records)
    if any(str(tid) in st.get("drafts",{}) or any(x["test_id"]==tid and x.get("status","pending")=="pending" for x in st.get("test_results",[])) for st in records.values()):raise HTTPException(409,"Есть незавершённые работы или работы на проверке")
    for t in tests:
        if t["id"]==tid:t["archived"]=True
    save_tests_db(tests)
    return {"ok":True}

@app.get("/api/tests/{tid}")
async def edit_data(tid:int,r:Request):
    require_admin(r)
    return find_test(tid)

def finish(st,key):
    draft=st["drafts"].pop(key)
    t=draft["test"]
    rows=[]
    for i,q in enumerate(t["questions"]):
        kind=q.get("kind","single")
        a=draft["answers"].get(str(i))
        correct=q["correct"]
        rows.append(dict(question=q["text"],options=q.get("options",[]),image_url=q.get("image_url",""),
            user_answer=a,correct_answer=correct,is_correct=a is not None and normal(a,kind)==normal(correct,kind)))
    count=sum(x["is_correct"] for x in rows)
    score=round(100*count/max(len(rows),1))
    at=min(time.time(),draft["end"] or time.time())
    dt=datetime.utcfromtimestamp(at)+timedelta(hours=TZ_OFFSET)
    result=dict(test_id=t["id"],attempt=draft["id"],test_title=t["title"],test_subject=t.get("subject",""),
        score=score,correct=count,total=len(rows),grade=5 if score>=90 else 4 if score>=70 else 3 if score>=50 else 2,
        date=dt.strftime("%d.%m.%Y"),at=at,results=rows,status="practice" if t.get("mode")=="practice" else "pending")
    st.setdefault("test_results",[]).insert(0,result)
    return result

def expire(s):
    changed=False
    for st in s.values():
        for key,d in list(st.get("drafts",{}).items()):
            if d["end"] and time.time()>=d["end"]:
                finish(st,key)
                changed=True
    if changed:save_students(s)

def public_result(v):
    if v.get("status") in ("accepted","practice"):return v
    return {k:x for k,x in v.items() if k in ("test_id","attempt","test_title","test_subject","status","date","at","total")}

@app.get("/api/admin/tests")
async def admin_tests(r:Request):
    require_admin(r)
    s=get_students()
    expire(s)
    return [dict(t,questions_count=len(t["questions"]),results=[dict(x,student=n) for n,st in s.items()
        for x in st.get("test_results",[]) if x["test_id"]==t["id"]]) for t in get_tests_db()]

@app.get("/api/student/{name}/quizzes")
async def quizzes(name:str):
    s=get_students()
    expire(s)
    st=s[name]
    return {"tests":[dict({k:t.get(k) for k in ("title","id","subject","description","mode","deadline","time_limit")},
        count=len(t["questions"]),started=str(t["id"]) in st.get("drafts",{}),
        closed=bool(t.get("deadline") and t["deadline"]<day24())) for t in get_tests_db() if not t.get("archived") and assigned(t,name)],
        "results":[public_result(x) for x in st.get("test_results",[])]}

@app.post("/api/student/{name}/quiz/{tid}/{action}")
async def quiz(name:str,tid:int,action:str,data:dict):
    s=get_students()
    st=s[name]
    t=find_test(tid,name)
    key=str(tid)
    drafts=st.setdefault("drafts",{})
    draft=drafts.get(key)
    prior=next((x for x in st.get("test_results",[]) if x["test_id"]==tid),None)
    if draft and draft["end"] and time.time()>=draft["end"]:
        result=finish(st,key)
        save_students(s)
        return {"result":public_result(result)}
    if action=="start":
        if not draft:
            if prior and prior.get("status","pending") in ("pending","accepted"):raise HTTPException(409,"Тест уже сдан")
            end=time.time()+t["time_limit"]*60 if t.get("time_limit") else None
            if t.get("deadline"):
                deadline=(date.fromisoformat(t["deadline"])+timedelta(days=1)-date(1970,1,1)).days*86400-TZ_OFFSET*3600
                if deadline<=time.time():raise HTTPException(409,"Срок сдачи истёк")
                end=min(end or deadline,deadline)
            if t.get("shuffle"):
                random.shuffle(t["questions"])
                for q in t["questions"]:
                    if q.get("kind","single") not in ("single","multi"):continue
                    order=list(range(len(q["options"])))
                    random.shuffle(order)
                    q["options"]=[q["options"][i] for i in order]
                    q["correct"]=[order.index(i) for i in q["correct"]] if isinstance(q["correct"],list) else order.index(q["correct"])
            draft=drafts[key]=dict(id=uid(),answers={},end=end,test=t)
            save_students(s)
        return dict(id=draft["id"],title=t["title"],answers=draft["answers"],remaining=max(0,draft["end"]-time.time()) if draft["end"] else None,
            questions=[{k:v for k,v in q.items() if k!="correct"} for q in draft["test"]["questions"]])
    if not draft or draft["id"]!=data.get("id"):
        if prior and prior.get("attempt")==data.get("id"):return {"result":public_result(prior)}
        raise HTTPException(409,"Обновите список тестов")
    if action not in ("save","submit"):raise HTTPException(400)
    answers=data.get("answers")
    if not isinstance(answers,dict):raise HTTPException(400)
    for i,value in answers.items():
        if not i.isdigit() or int(i)>=len(draft["test"]["questions"]):raise HTTPException(400)
        q=draft["test"]["questions"][int(i)]
        kind=q.get("kind","single")
        if kind=="multi":
            if not isinstance(value,list) or any(type(v)!=int for v in value):raise HTTPException(400)
        elif kind=="single":
            if type(value)!=int:raise HTTPException(400)
        elif not isinstance(value,str) or len(value)>1000:raise HTTPException(400,"Сократите ответ")
    draft["answers"]=answers
    result=finish(st,key) if action=="submit" else None
    save_students(s)
    return {"result":public_result(result) if result else None}

@app.post("/api/admin/review")
async def review_result(data:dict,r:Request):
    require_admin(r)
    s=get_students()
    st=s[data["student"]]
    tid=data["id"]
    x=next((x for x in st.get("test_results",[]) if x["test_id"]==tid),None)
    if not x or x.get("attempt")!=data.get("attempt") or x.get("status","pending")!="pending":
        raise HTTPException(409,"Эта работа уже обработана")
    if data.get("accept"):
        x["status"]="accepted"
        st["grades"]=[g for g in st.get("grades",[]) if g.get("source")!="test" or g.get("test_id")!=tid]
        st["grades"].insert(0,dict(d=x["date"],iso=day24(),s=x.get("test_subject") or "Тест",t=x["test_title"],
            tp="Тест",g=x["grade"],c=f'{x["correct"]}/{x["total"]} ({x["score"]}%)',source="test",test_id=tid))
        recalc(st)
    else:x["status"]="retry"
    save_students(s)
    return {"ok":True}

@app.on_event("startup")
async def on_startup():
    print("🚀 http://localhost:8000  |  /admin")
    if not TG_AVAILABLE or BOT_TOKEN=="ВСТАВЬ_ТОКЕН_СЮДА" or ADMIN_ID==0:
        print("⚠️  Telegram бот не настроен.")
        return
    try:
        tg = build_bot_app()
        if not tg: return
        await tg.initialize()
        await tg.start()
        await tg.updater.start_polling()
        # Запускаем планировщик уведомлений в том же event loop
        asyncio.create_task(notification_scheduler(tg.bot))
        print("✅ Telegram бот запущен (polling)")
    except Exception as e:
        print(f"❌ Ошибка запуска бота: {e}")

@app.on_event("shutdown")
async def on_shutdown():
    global tg_app_ref
    if tg_app_ref:
        try:
            await tg_app_ref.updater.stop()
            await tg_app_ref.stop()
            await tg_app_ref.shutdown()
        except: pass
