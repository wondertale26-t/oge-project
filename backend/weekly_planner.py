"""Deterministic weekly availability planner. No model required."""
from pydantic import BaseModel,Field,model_validator
DAYS=['Понедельник','Вторник','Среда','Четверг','Пятница','Суббота','Воскресенье']
def mins(s):
    import re
    if not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',s):raise ValueError('Время: ЧЧ:ММ')
    h,m=map(int,s.split(':'));return h*60+m
def fmt(t):return f'{t//60:02d}:{t%60:02d}'
class Busy(BaseModel):
    day:int=Field(ge=0,le=6);start:str;end:str;title:str=Field(default='Занятие',max_length=80)
    @model_validator(mode='after')
    def valid(self):
        if mins(self.start)>=mins(self.end):raise ValueError('Конец занятия должен быть позже начала')
        return self
class PlannerInput(BaseModel):
    busy:list[Busy]=Field(default_factory=list,max_length=70);preferred_days:list[int]=Field(default_factory=lambda:list(range(7)),max_length=7)
    start:str='16:00';end:str='21:00';minutes:int=Field(default=30,ge=15,le=120);sessions:int=Field(default=4,ge=1,le=7)
    @model_validator(mode='after')
    def valid(self):
        if mins(self.end)-mins(self.start)<self.minutes:raise ValueError('Слишком короткое окно для занятия')
        if not self.preferred_days or any(d not in range(7) for d in self.preferred_days):raise ValueError('Выберите дни')
        self.preferred_days=sorted(set(self.preferred_days));return self

def build_plan(d,weak):
    candidates=[];start,end=mins(d.start),mins(d.end)
    for day in d.preferred_days:
        busy=[(mins(b.start),mins(b.end)) for b in d.busy if b.day==day]
        for t in range(start,end-d.minutes+1,15):
            if all(t+d.minutes<=a or t>=b for a,b in busy):
                candidates.append((day,t));break
    chosen=[]
    # Spread across the week: prefer the next day farthest from scheduled days.
    while candidates and len(chosen)<d.sessions:
        idx=0 if not chosen else max(range(len(candidates)),key=lambda i:min(abs(candidates[i][0]-x[0]) for x in chosen))
        chosen.append(candidates.pop(idx))
    chosen.sort(); plan=[]
    topics=[f"№{str(w.get('code','')).split('.')[0]} · {w.get('name','')}" for w in weak[:4]] or ['Диагностика по темам','Практика и разбор ошибок']
    for i,(day,t) in enumerate(chosen):plan.append({'day':day,'start':fmt(t),'end':fmt(t+d.minutes),'topic':topics[i%len(topics)]})
    summary='Свободные окна для подготовки: '+('; '.join(f"{DAYS[x['day']]} {x['start']}–{x['end']}: {x['topic']}" for x in plan) or 'нет подходящих окон')+'. Занятые интервалы: '+('; '.join(f'{DAYS[b.day]} {b.start}–{b.end}' for b in d.busy) or 'не указаны')
    return {'settings':d.model_dump(),'plan':plan,'missing':d.sessions-len(plan),'summary':summary}
