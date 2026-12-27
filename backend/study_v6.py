"""Bounded educational question notes and historical comparisons; no extra LLM calls."""
import re,random
from datetime import date,timedelta
from decimal import Decimal, InvalidOperation

def note(c,sid,topic,message):
    # Store only learning questions, bounded in length and retention; avoid contact details.
    msg=re.sub(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|(?:\+?\d[\s()-]*){10,}', '[скрыто]',str(message))[:240]
    c.execute('INSERT INTO study_notes(student_id,topic,question) VALUES(?,?,?)',(sid,topic,msg))
    c.execute('DELETE FROM study_notes WHERE student_id=? AND (created_at<datetime(\'now\',\'-90 days\') OR rowid NOT IN (SELECT rowid FROM study_notes WHERE student_id=? ORDER BY rowid DESC LIMIT 40))',(sid,sid))

def history(c,sid):
    rows=c.execute("SELECT date(created_at) day,count(*) attempts,sum(CASE WHEN is_correct=1 AND is_guessed=0 THEN 1 ELSE 0 END) correct FROM attempts WHERE student_id=? AND grading_status!='pending' AND created_at>=date('now','-83 days') GROUP BY day ORDER BY day",(sid,)).fetchall()
    days=[dict(x) for x in rows]
    today=date.today();cut=(today-timedelta(days=6)).isoformat();prev=(today-timedelta(days=13)).isoformat()
    def agg(rs):
        n=sum(r['attempts'] for r in rs);ok=sum(r['correct'] for r in rs);return {'attempts':n,'correct':ok,'accuracy':round(100*ok/n) if n else None}
    current=agg([r for r in days if r['day']>=cut]);previous=agg([r for r in days if prev<=r['day']<cut])
    topics=[]
    for r in c.execute("SELECT kes_code,CASE WHEN date(created_at)>=? THEN 1 ELSE 0 END recent,count(*) attempts,sum(CASE WHEN is_correct=1 AND is_guessed=0 THEN 1 ELSE 0 END) correct FROM attempts WHERE student_id=? AND grading_status!='pending' AND date(created_at)>=? GROUP BY kes_code,recent",(cut,sid,prev)):
        topics.append(dict(r))
    notes=[dict(x) for x in c.execute("SELECT topic,question,created_at FROM study_notes WHERE student_id=? AND created_at>=datetime('now','-90 days') ORDER BY rowid DESC LIMIT 12",(sid,))]
    portrait=c.execute("SELECT summary,updated_at FROM study_portraits WHERE student_id=? AND updated_at>=datetime('now','-90 days')",(sid,)).fetchone()
    return {'portrait':dict(portrait) if portrait else None,'daily_history':days,'current_7_days':current,'previous_7_days':previous,'change_pp':current['accuracy']-previous['accuracy'] if current['accuracy'] is not None and previous['accuracy'] is not None else None,'topic_periods':topics,'recent_learning_questions':notes}

def seed_demo_students(tasks,db,target=30):
    """Top up to 30 synthetic profiles without touching existing people or stats."""
    groups={}
    for t in tasks.values():
        topic=str(t.get('zone',''))
        n=topic.split('.')[0]
        if (n.isdigit() and 1<=int(n)<=25 and not any(t.get(k) for k in
                ('incomplete','authored','legacy_demo','_retired_bank','_answer_conflict')) and
                (int(n)>19 or str(t.get('answer') or '').strip())):
            groups.setdefault(topic,[]).append(t)
    if not groups:raise ValueError('Нет заданий для статистики классов')
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        existing=c.execute('SELECT count(*) FROM demo_students').fetchone()[0]
        used={(r[0],r[1],r[2]) for r in c.execute("SELECT cls,last_name,first_name FROM students")}
        firsts=['София','Ульяна','Полина','Ева','Алиса','Арина','Ольга','Виктория','Анна','Мария',
                'Даниил','Тимофей','Марк','Фёдор','Тимур','Михаил','Артём','Илья','Иван','Сергей']
        families=['Лавров','Зимин','Дроздов','Соколов','Смирнов','Петров','Морозов','Соловьёв','Макаров','Егоров',
                  'Орлов','Белкин','Устинов','Фомин','Беляев','Гусев','Крылов','Волков','Белов','Зайцев']
        rng=random.Random(1257430) if existing==0 else random.SystemRandom()
        created=attempts=0
        for i in range(existing+1,target+1):
            cls=('9А','9Б')[(i-1)//5%2]
            for _ in range(500):
                j=rng.randrange(len(firsts))
                last=rng.choice(families)+('а' if j<10 else '')
                first=firsts[j]
                if (cls,last,first) not in used:break
            else:raise ValueError('Не удалось подобрать свободное имя профиля')
            sid=c.execute('INSERT INTO students(cls,last_name,first_name) VALUES(?,?,?)',(cls,last,first)).lastrowid
            c.execute('INSERT INTO demo_students VALUES(?)',(sid,));created+=1;used.add((cls,last,first))
            topics=sorted(groups)
            weak=rng.sample(topics,min(5,len(topics)))
            strength=rng.uniform(.49,.90)
            trend=rng.choice([-.16,-.09,.00,.11,.21])
            if i==1:
                strength,trend=.65,.20
            picked=set(rng.sample(range(3,72),rng.randrange(30,48)))|{0,1,2,7,8,11}
            for offset in sorted(picked,reverse=True):
                # Multiple actions inside a plausible evening session, not a row-at-midnight fixture.
                age=(date.today()-timedelta(days=offset)).isoformat()
                hour=rng.choice([15,16,17,18,19])
                begin=f"{age} {hour:02d}:00:00"
                c.execute("INSERT INTO learning_events(student_id,kind,seconds,created_at) VALUES(?,?,0,?)",(sid,'visit',begin))
                counter=rng.randint(3,7)+(rng.randint(0,2) if offset<7 else 0)
                for j in range(counter):
                    z=rng.choice([z for z in topics if z.split('.')[0] in ('1','2','3','4','5','8','24')] or topics) if j==0 else rng.choice(weak if rng.random()<.30 else topics)
                    n=int(z.split('.')[0]); t=rng.choice(groups[z])
                    guess=n<=19 and rng.random()<.05
                    recent=max(0.0,1-offset/24)
                    prob=max(.20,min(.97,strength-(.22 if z in weak else 0)+trend*recent))
                    if i==1 and offset<7 and j < 3:prob=.93
                    ok=not guess and rng.random()<prob
                    check='correct' if ok else 'incorrect'
                    if n>=20 and offset<=2 and i%6==0 and j==0:
                        check='pending';ok=False
                    seconds=rng.randrange(45,355) if n<=19 else rng.randrange(200,720)
                    stamp=f"{age} {hour:02d}:{min(59,4+j*6):02d}:{rng.randrange(60):02d}"
                    reference=str(t.get('answer') or '')
                    if n>19:
                        answer="Указал идею и записал вычисления." if ok else "Разобрал условие; обоснование ещё не закончено."
                    elif ok:answer=reference
                    else:
                        try:
                            answer=str(Decimal(reference.replace(',','.'))+1)
                            if not Decimal(answer).is_finite():answer="0"
                        except InvalidOperation:
                            answer="0" if reference!="0" else "1"
                    cause=None if ok or check=='pending' else 8 if guess else rng.choice([1,2,3,4,5,6,7])
                    c.execute("INSERT INTO attempts(student_id,qid,kes_code,user_answer,is_correct,is_guessed,time_spent_sec,error_cause_id,grading_status,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                              (sid,t['qid'],z,answer,int(ok),int(guess),seconds,cause,check,stamp))
                    c.execute("INSERT INTO learning_events(student_id,kind,qid,seconds,created_at) VALUES(?,?,?,?,?)",(sid,'heartbeat',t['qid'],seconds,stamp));attempts+=1
                    if not ok and rng.random()<.24:
                        c.execute("INSERT INTO learning_events(student_id,kind,qid,seconds,created_at) VALUES(?,?,?,0,?)",(sid,'ai_help',t['qid'],stamp))
            for z in weak:
                note(c,sid,z,rng.choice(['С чего начать задание по теме ','Какие формулы нужны в теме ','Как проверить результат в теме '])+z+'?')

    total=existing+created
    return {'created':created,'total':total,'attempts_added':attempts,'message':f'Учеников: {total}. Добавлено: {created}, учебных попыток: {attempts}. Реальные данные не изменены.'}
