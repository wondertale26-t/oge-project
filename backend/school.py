"""Small subject-specific sets, assignments and initial practice histories."""
import json, random, secrets, time
from fastapi import Request, HTTPException
from pydantic import BaseModel,Field

class Assignment(BaseModel):
    pupil:int
    topics:list[str]=Field(min_length=1,max_length=7)

def choose(rows,topics,rng):
    selected=[]
    for z in dict.fromkeys(topics):
        pool=[t for t in rows if not any(t.get(k) for k in ('incomplete','legacy_demo','_answer_conflict')) and t.get('zone','').split('.')[0]==z and t.get('qid') not in {x['qid'] for x in selected}]
        if not pool:raise HTTPException(422,'В этом разделе нет доступных заданий.')
        selected.append(rng.choice(pool))
    return selected

def save(c,code,rows):
    c.execute('INSERT INTO variants(code,tasks_json,snapshot_json) VALUES(?,?,?)',(code,json.dumps([x['qid'] for x in rows]),json.dumps(rows,ensure_ascii=False)))

INFO=['И1','И2','И3','И4','И5','И8']
def histories(db,tasks):
    rng=random.Random(926)
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS homework(student_id INTEGER REFERENCES students(id) ON DELETE CASCADE,code TEXT REFERENCES variants(code),title TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP,PRIMARY KEY(student_id,code))')
        c.execute('CREATE TABLE IF NOT EXISTS seeded_history(student_id INTEGER PRIMARY KEY REFERENCES students(id) ON DELETE CASCADE)')
        for (sid,) in c.execute('SELECT student_id FROM demo_students EXCEPT SELECT student_id FROM seeded_history').fetchall():
            try:sets=[choose(tasks,INFO,rng) for _ in range(2)]
            except HTTPException:return
            for days,rows in zip([10,2],sets):
                code='IT-'+secrets.token_hex(5)
                save(c,code,rows)
                start=int(time.time())-days*86400-rng.randint(0,1200)
                end=start+rng.randint(820,1720)
                eid=c.execute("INSERT INTO exams(student_id,code,started,deadline,finished,status) VALUES(?,?,?,?,?,'finished')",(sid,code,start,start+1800,end)).lastrowid
                for item in rows:
                    ans=item['answer'].split('|')[0];ok=rng.random()<.54+(sid%5)*.08
                    if not ok:ans=str(int(ans)+1) if ans.isdigit() else ans[:-1] or '?'
                    st='correct' if ok else 'incorrect'
                    c.execute('INSERT INTO exam_answers VALUES(?,?,?,?,?,?)',(eid,item['qid'],ans,st,int(ok),'Верно' if ok else 'Ответ не совпадает с ключом'))
                    c.execute("""INSERT INTO attempts(student_id,qid,kes_code,user_answer,is_correct,time_spent_sec,grading_status,mode,exam_id,created_at)
                    VALUES(?,?,?,?,?,?,?,'exam',?,datetime(?,'unixepoch'))""",(sid,item['qid'],item['zone'],ans,int(ok),(end-start)//6,st,eid,end))
            c.execute('INSERT INTO seeded_history VALUES(?)',(sid,))

def install(app,db,student,require_admin,tasks,variant):
    @app.post('/api/v2/teacher/homework')
    def assign(d:Assignment,request:Request):
        require_admin(request)
        if any(z not in INFO+[str(n) for n in range(1,26)] for z in d.topics):raise HTTPException(422,'Выберите темы')
        code='HW-'+secrets.token_hex(6)
        with db() as c:
            if not c.execute('SELECT 1 FROM credentials WHERE student_id=?',(d.pupil,)).fetchone():raise HTTPException(404,'У ученика нет логина')
            rows=choose(tasks.values(),d.topics,secrets.SystemRandom())
            save(c,code,rows)
            c.execute('INSERT INTO homework(student_id,code,title) VALUES(?,?,?)',(d.pupil,code,' · '.join(dict.fromkeys(d.topics))))
        return {'code':code}
    @app.get('/api/v2/homework')
    def student_work(request:Request):
        sid=student(request)
        with db() as c:return [dict(r) for r in c.execute("""SELECT h.*,count(p.qid) done FROM homework h LEFT JOIN practice_marks p ON h.code=p.code AND h.student_id=p.student_id WHERE h.student_id=? GROUP BY h.code ORDER BY h.rowid DESC""",(sid,))]
    @app.get('/api/v2/teacher/homework')
    def teacher_work(request:Request):
        require_admin(request)
        with db() as c:return [dict(r) for r in c.execute("""SELECT h.*,cr.login,count(p.qid) done,sum(CASE WHEN p.status='correct' THEN 1 ELSE 0 END) correct FROM homework h JOIN credentials cr ON cr.student_id=h.student_id LEFT JOIN practice_marks p ON h.code=p.code AND h.student_id=p.student_id GROUP BY h.code ORDER BY h.rowid DESC""")]
