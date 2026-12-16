"""La Bóveda del Activo Fijo: realtime 4-team classroom web game.
Run: python app.py ; Python 3.10+ with fastapi + uvicorn.
"""
import os,json,sqlite3,secrets,time,random
from pathlib import Path
from fastapi import FastAPI,Request,HTTPException
from fastapi.responses import HTMLResponse,JSONResponse,Response
from io import BytesIO
import qrcode
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel,Field
from typing import Optional
ROOT=Path(__file__).resolve().parent
BANK=json.loads((ROOT/'questions.json').read_text(encoding='utf-8'))
DB=os.getenv('DB_FILE',str(ROOT/'game_v2.db'))
ADMIN_PIN=os.getenv('ADMIN_PIN','2468')
DURATION=600
app=FastAPI(title='La Bóveda del Activo Fijo')
# Mismo banco de 30 preguntas para cada equipo, pero orden de preguntas y
# alternativas distintos. El identificador de cada equipo fija su secuencia.
DECKS={}
for slot in 'ABCD':
    rnd=random.Random(f'boveda-tema5-v2-{slot}')
    deck=[]
    for source in BANK:
        original=source['opts']
        order=list(range(len(original)))
        rnd.shuffle(order)
        q=dict(source)
        q['opts']=[original[i] for i in order]
        q['a']=order.index(source['a'])
        deck.append(q)
    rnd.shuffle(deck)
    DECKS[slot]=deck
assert len(BANK)==30 and all(len(d)==30 for d in DECKS.values())
assert all({q['id'] for q in d}=={q['id'] for q in BANK} for d in DECKS.values())
app.mount('/static',StaticFiles(directory=str(ROOT/'static')),name='static')
def conn():
 c=sqlite3.connect(DB,timeout=20,isolation_level=None);c.row_factory=sqlite3.Row;c.execute('PRAGMA journal_mode=WAL');return c
def initialize():
 with conn() as c:
  c.execute('CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY CHECK(id=1),started REAL,end REAL,phase TEXT)')
  c.execute("INSERT OR IGNORE INTO state(id,started,end,phase) VALUES(1,NULL,NULL,'lobby')")
  c.execute('CREATE TABLE IF NOT EXISTS teams (slot TEXT PRIMARY KEY, name TEXT,token TEXT UNIQUE,question INTEGER DEFAULT 0, correct INTEGER DEFAULT 0,answered INTEGER DEFAULT 0,finished REAL)')
  c.execute('CREATE TABLE IF NOT EXISTS answers (slot TEXT,idx INTEGER, choice INTEGER,correct INTEGER,ts REAL,PRIMARY KEY(slot,idx))')
initialize()
def state(c):return dict(c.execute('SELECT * FROM state WHERE id=1').fetchone())
def ready(c):
 st=state(c);now=time.time();
 if st['phase']=='running' and st['end']<=now:
  c.execute("UPDATE state SET phase='ended' WHERE id=1");st['phase']='ended'
 return st
def sanitized(v):return ' '.join(v.strip().split())[:32]
def team_summary(c):
 rows=c.execute('SELECT slot,name,answered,correct,question,finished FROM teams').fetchall()
 result=[dict(x) for x in rows]
 # Solo cuenta la cantidad respondida. Empates: mismo puesto y mismo premio.
 result.sort(key=lambda r:(-r['answered'],r['slot']))
 for idx,team in enumerate(result):
  team['place']=1+len({x['answered'] for x in result if x['answered']>team['answered']})
  team['winner']=team['place']==1
 return result
@app.get('/',response_class=HTMLResponse)
def index():return (ROOT/'static'/'index.html').read_text(encoding='utf-8')
@app.get('/qr.png')
def qr_png(request: Request):
    # The actual public host is determined from the request when deployed.
    public_base = str(request.base_url).rstrip('/') + '/'
    img = qrcode.make(public_base, box_size=12, border=3)
    out = BytesIO()
    img.save(out, format='PNG')
    return Response(out.getvalue(), media_type='image/png', headers={'Cache-Control': 'no-store'})

@app.get('/admin',response_class=HTMLResponse)
def admin():return (ROOT/'static'/'admin.html').read_text(encoding='utf-8')
@app.get('/api/state')
def get_state():
 with conn() as c:
  st=ready(c); return {'phase':st['phase'],'started':st['started'],'ends_at':st['end'],'server_now':time.time(),'remaining':max(0,round((st['end'] or 0)-time.time())) if st['end'] else DURATION,'teams':team_summary(c),'capacity':4,'total_questions':len(BANK)}
class Join(BaseModel):name:str=Field(min_length=1,max_length=50)
@app.post('/api/join')
def join(data:Join):
 name=sanitized(data.name)
 if not name:raise HTTPException(400,'Escribe un nombre para tu equipo.')
 with conn() as c:
  c.execute('BEGIN IMMEDIATE')
  st=ready(c)
  if st['phase']!='lobby':raise HTTPException(409,'La inscripción está cerrada: el juego ya comenzó.')
  existing=c.execute('SELECT slot FROM teams WHERE lower(name)=lower(?)',(name,)).fetchone()
  if existing:raise HTTPException(409,'Ese nombre ya está ocupado. Elijan otro.')
  used={x['slot'] for x in c.execute('SELECT slot FROM teams')}
  slot=next((x for x in 'ABCD' if x not in used),None)
  if slot is None:raise HTTPException(409,'Los cuatro lugares ya están ocupados.')
  token=secrets.token_urlsafe(32)
  c.execute('INSERT INTO teams(slot,name,token) VALUES(?,?,?)',(slot,name,token))
  c.commit()
  return {'token':token,'slot':slot,'name':name}
def auth(c,token):
 if not token:raise HTTPException(401,'Primero registra tu equipo.')
 row=c.execute('SELECT * FROM teams WHERE token=?',(token,)).fetchone()
 if row is None:raise HTTPException(401,'Este acceso no pertenece a un equipo vigente.')
 return dict(row)
@app.get('/api/me')
def me(token:str):
 with conn() as c:
  st=ready(c);tm=auth(c,token)
  response={'slot':tm['slot'],'name':tm['name'],'answered':tm['answered'],'correct':tm['correct'],'question_number':tm['question'],'phase':st['phase'],'ends_at':st['end'],'server_now':time.time(),'total_questions':len(DECKS[tm['slot']])}
  if st['phase']=='running' and tm['question']<len(DECKS[tm['slot']]):
   q=DECKS[tm['slot']][tm['question']]
   response['question']={'q':q['q'],'opts':q['opts'],'cat':q['cat'],'number':tm['question']+1}
  return response
class Answer(BaseModel):token:str;choice:int
@app.post('/api/answer')
def answer(data:Answer):
 with conn() as c:
  c.execute('BEGIN IMMEDIATE');st=ready(c);tm=auth(c,data.token)
  if st['phase']!='running':raise HTTPException(409,'El tiempo terminó o el juego aún no comienza.')
  i=tm['question']; deck=DECKS[tm['slot']]
  if i>=len(deck):raise HTTPException(409,'Ya respondiste las 30 preguntas de tu equipo.')
  q=deck[i]
  if data.choice<0 or data.choice>=len(q['opts']):raise HTTPException(400,'Opción no válida')
  right=int(data.choice==q['a']); finish=time.time() if i==len(deck)-1 else None
  c.execute('INSERT INTO answers(slot,idx,choice,correct,ts) VALUES(?,?,?,?,?)',(tm['slot'],i,data.choice,right,time.time()))
  c.execute('UPDATE teams SET question=question+1,answered=answered+1,correct=correct+?,finished=COALESCE(finished,?) WHERE slot=?',(right,finish,tm['slot']))
  c.commit();return {'correct':bool(right),'correct_text':q['opts'][q['a']],'why':q['why'],'answered':i+1,'correct_total':tm['correct']+right}
class Pin(BaseModel):pin:str
@app.post('/api/admin/start')
def start(data:Pin):
 if not secrets.compare_digest(data.pin,ADMIN_PIN):raise HTTPException(403,'Código incorrecto')
 with conn() as c:
  c.execute('BEGIN IMMEDIATE');s=ready(c)
  if s['phase']!='lobby':raise HTTPException(409,'La partida ya se inició.')
  n=c.execute('SELECT COUNT(*) FROM teams').fetchone()[0]
  if n!=4:raise HTTPException(409,f'Faltan equipos: hay {n} de 4 inscritos.')
  now=time.time();c.execute("UPDATE state SET started=?,end=?,phase='running' WHERE id=1",(now,now+DURATION));c.commit()
  return {'ok':True,'ends_at':now+DURATION}
@app.post('/api/admin/end')
def end(data:Pin):
 if not secrets.compare_digest(data.pin,ADMIN_PIN):raise HTTPException(403,'Código incorrecto')
 with conn() as c:c.execute("UPDATE state SET phase='ended' WHERE id=1")
 return {'ok':True}
@app.post('/api/admin/reset')
def reset(data:Pin):
 if not secrets.compare_digest(data.pin,ADMIN_PIN):raise HTTPException(403,'Código incorrecto')
 with conn() as c:
  c.execute('BEGIN IMMEDIATE');c.execute('DELETE FROM answers');c.execute('DELETE FROM teams');c.execute("UPDATE state SET started=NULL,end=NULL,phase='lobby' WHERE id=1");c.commit()
 return {'ok':True}
if __name__=='__main__':
 import uvicorn
 uvicorn.run('app:app',host='0.0.0.0',port=int(os.getenv('PORT',8000)))
