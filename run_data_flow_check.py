"""End-to-end check of app/data.py against an in-memory fake of the Supabase client.

No network or Supabase project is needed. Run from the backend folder:
    python tests/run_data_flow_check.py
(Requires the packages from requirements.txt to be installed.)
"""
import uuid, sys, os
from datetime import date, timedelta, datetime
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from fastapi import HTTPException

class Res:
    def __init__(s,data): s.data=data
class Q:
    def __init__(s,db,name): s.db,s.name,s.f,s.op,s.payload,s.ord,s.lim,s.conf=db,name,[],'select',None,[],None,None
    def select(s,*a,**k): return s
    def insert(s,row): s.op,s.payload='insert',row; return s
    def upsert(s,row,on_conflict=None): s.op,s.payload,s.conf='upsert',row,on_conflict; return s
    def update(s,row): s.op,s.payload='update',row; return s
    def delete(s): s.op='delete'; return s
    def eq(s,k,v): s.f.append(lambda r:r.get(k)==v); return s
    def lt(s,k,v): s.f.append(lambda r:str(r.get(k))<str(v)); return s
    def lte(s,k,v): s.f.append(lambda r:str(r.get(k))<=str(v)); return s
    def gte(s,k,v): s.f.append(lambda r:str(r.get(k))>=str(v)); return s
    def in_(s,k,vs): s.f.append(lambda r:r.get(k) in vs); return s
    def ilike(s,k,p): s.f.append(lambda r:p.strip('%').lower() in str(r.get(k)).lower()); return s
    def order(s,k,desc=False): s.ord.append((k,desc)); return s
    def limit(s,n): s.lim=n; return s
    def execute(s):
        t=s.db.t.setdefault(s.name,[])
        if s.op=='insert':
            rows=s.payload if isinstance(s.payload,list) else [s.payload]; out=[]
            for r in rows:
                r={**r}; r.setdefault('id',str(uuid.uuid4())); r.setdefault('done',False)
                if s.name=='reminders': r.setdefault('status','pending')
                t.append(r); out.append(r)
            return Res(out)
        if s.op=='upsert':
            keys=s.conf.split(','); r={**s.payload}
            for e in t:
                if all(e.get(k)==r.get(k) for k in keys): e.update(r); return Res([e])
            r.setdefault('id',str(uuid.uuid4())); t.append(r); return Res([r])
        m=[r for r in t if all(f(r) for f in s.f)]
        if s.op=='update':
            for r in m: r.update(s.payload)
            return Res(m)
        if s.op=='delete':
            for r in m: t.remove(r)
            return Res(m)
        for k,desc in reversed(s.ord): m.sort(key=lambda r:str(r.get(k)),reverse=desc)
        return Res(m[:s.lim] if s.lim else m)
class DB:
    def __init__(s): s.t={}
    def table(s,n): return Q(s,n)

import importlib
auth=importlib.import_module('app.auth'); data=importlib.import_module('app.data')
db=DB(); U=auth.CurrentUser(id='u1',email='a@b.c',role='student',name='A',timezone='Asia/Kolkata',token='t',db=db,profile={})
today=data.today_str(U); tomorrow=(date.fromisoformat(today)+timedelta(days=1)).isoformat()
FAILS=[]
def ok(c,m):
    print(('PASS ' if c else 'FAIL ')+m)
    if not c: FAILS.append(m)

e1=data.create_event(U,{'title':'DBMS lecture','type':'Class','date':tomorrow,'start_time':'10:00','end_time':'11:00','remind_minutes':30})
ok(e1['verified'] and any(r['event_id']==e1['id'] for r in db.t['reminders']),'create_event saves, verifies and creates a reminder row')
try: data.create_event(U,{'title':'Clash','type':'Other','date':tomorrow,'start_time':'10:30','end_time':'11:30'}); ok(False,'conflict should be rejected')
except HTTPException as ex: ok(ex.status_code==409 and ex.detail['conflicts'][0]['title']=='DBMS lecture','overlap returns 409 with the clashing event')
forced=data.create_event(U,{'title':'Clash','type':'Other','date':tomorrow,'start_time':'10:30','end_time':'11:30'},force=True); ok(forced['verified'],'force=True saves anyway')
u=data.update_event(U,forced['id'],{'start_time':'12:00','end_time':'13:00'}); ok(u['start_time']=='12:00','update_event moves it without conflict')
try: data.update_event(U,forced['id'],{'end_time':'11:00'}); ok(False,'bad time')
except HTTPException as ex: ok(ex.status_code==422,'end before start rejected (422)')
past=(date.fromisoformat(today)-timedelta(days=2)).isoformat()
data.create_event(U,{'title':'Old thing','type':'Study','date':past,'start_time':'09:00','end_time':'10:00'})
ok([m['title'] for m in data.missed_events(U)]==['Old thing'],'missed_events lists past undone events')
d=data.delete_event(U,forced['id']); ok(d['deleted'] and not any(r['id']==forced['id'] for r in db.t['events']),'delete_event removes and verifies')
fs=data.free_slots_for(U,tomorrow); ok(fs and all(s['start']!='10:00' for s in fs),'free_slots_for skips the busy hour: '+str(fs[:2]))
try: data.get_event(db,'nope'); ok(False,'404')
except HTTPException as ex: ok(ex.status_code==404,'unknown event -> 404')

p=data.propose_plan(U,{'goal':'DBMS exam','days':5,'per_day':2,'length':45,'window_from':'14:00','window_to':'18:00','start':tomorrow})
ok(p['summary']['sessions']>0 and all('14:00'<=s['start_time'] and s['end_time']<='18:00' for s in p['sessions']) and not any(s['overlaps'] for s in p['sessions']),'propose_plan stays inside the window, length 45: %d sessions'%p['summary']['sessions'])
ok(len(db.t['events'])==2,'propose_plan saves nothing')
p2=data.propose_plan(U,{'goal':'DBMS exam','days':5,'per_day':2,'length':45,'window_from':'14:00','window_to':'18:00','start':tomorrow,'variant':2})
ok(p2['variant_label']=='Latest slots first' and p2['sessions']!=p['sessions'],'variant 2 gives another plan')
try: data.propose_plan(U,{'goal':'x','window_from':'18:00','window_to':'09:00'}); ok(False,'bad window')
except HTTPException as ex: ok(ex.status_code==422,'bad time window -> 422')
n0=len(db.t['events']); acc=data.accept_plan(U,[{k:v for k,v in s.items() if k!='overlaps'} for s in p['sessions']])
ok(acc['saved']==len(p['sessions']) and len(db.t['events'])==n0+acc['saved'] and acc['verified'],'accept_plan saves and verifies %d sessions'%acc['saved'])
try: data.accept_plan(U,[{'title':'x','date':tomorrow,'start_time':'10:15','end_time':'10:45'}]); ok(False,'overlap on accept')
except HTTPException as ex: ok(ex.status_code==409,'accept_plan blocks overlapping sessions (409)')
data.create_task(U,{'title':'Submit OS assignment','due':(date.fromisoformat(today)+timedelta(days=4)).isoformat(),'priority':'High'}) if 'create_task' in dir(data) else None
auto=data.propose_plan(U,{'days':7,'per_day':2,'length':60})
ok(isinstance(auto['sessions'],list),'auto plan (no goal) runs: %d sessions'%auto['summary']['sessions'])

T=auth.CurrentUser(id='t1',email='t@b.c',role='teacher',name='T',timezone='Asia/Kolkata',token='t',db=db,profile={})
db.t['classes']=[{'id':'c1','user_id':'t1','name':'11A','subject':'Physics'}]
def absent(d,rolls,lec='',**k): return data.save_absent(T,{'class_id':'c1','date':d,'lecture':lec,'rolls':rolls,**k})
days=[(date.fromisoformat(today)-timedelta(days=i)).isoformat() for i in range(0,4)]
absent(days[0],'7, 12-13'); absent(days[1],'7'); absent(days[2],'3, 7'); absent(days[3],'',nobody_absent=True)
r=data.save_absent(T,{'class_id':'c1','date':days[0],'lecture':'','rolls':'7, 12'}); ok(len(db.t['absent_records'])==4,'same date+class+lecture updates (no duplicate)')
rep=data.absent_report(T,'all','c1'); top=rep['ranking'][0]
ok(rep['lectures']==4 and top['roll']==7 and top['absences']==3 and top['needs_attention'],'report: roll 7 absent 3/4 flagged -> '+str(top))
for bad,msg in [({'rolls':'abc'},'invalid roll'),({'rolls':''},'empty'),({'rolls':'5','date':(date.fromisoformat(today)+timedelta(days=3)).isoformat()},'future date')]:
    try: data.save_absent(T,{'class_id':'c1','date':today,'lecture':'',**bad}); ok(False,msg)
    except HTTPException as ex: ok(ex.status_code in(422,),'rejects '+msg)
try: data.save_absent(T,{'class_id':'zzz','date':today,'rolls':'5'}); ok(False,'unknown class')
except HTTPException as ex: ok(ex.status_code==404,'unknown class -> 404')

db.t['subject_attendance_summary']=[{'id':'s1','name':'DBMS','present':18,'total':26,'target_percent':75},{'id':'s2','name':'OS','present':0,'total':0,'target_percent':75}]
a=data.attendance_summary(db); ok(a[0]['percent']==69 and a[0]['classes_needed']==6 and a[1]['percent']==0,'attendance: 18/26=69%, 6 more classes needed -> '+str(a[0]['classes_needed']))

# ---------------------------------------------------------------- per-mode schemas, storage and reminders
from datetime import timezone
dbmod=importlib.import_module('app.db'); pers=importlib.import_module('app.routers.personal'); sched=importlib.import_module('app.scheduler'); sch=importlib.import_module('app.schemas')
class PG:
    def __init__(s): s.schema_used=None
    def schema(s,name): s.schema_used=name; return s
    def from_(s,table): return (s.schema_used,table)
class FC: 
    def __init__(s): s.postgrest=PG(); s.storage='storage-api'
m=dbmod.ModeDB(FC(),'teacher'); ok(m.table('classes')==('teacher','classes') and m.storage=='storage-api','ModeDB reads the teacher schema only')
try: dbmod.ModeDB(FC(),'public'); ok(False,'bad schema')
except ValueError: ok(True,'ModeDB refuses any schema that is not student/teacher/general')
ok([dbmod.bucket_for(r) for r in dbmod.SCHEMAS]==['student-files','teacher-files','general-files'],'each mode has its own storage bucket')

class Bucket:
    def __init__(s,log,name): s.log,s.name=log,name
    def create_signed_upload_url(s,path): s.log.append((s.name,path)); return {'token':'t','path':path}
class Store:
    def __init__(s): s.log=[]
    def from_(s,name): return Bucket(s.log,name)
class DBS(DB):
    def __init__(s): super().__init__(); s.storage=Store()
dbs=DBS(); S1=auth.CurrentUser(id='u1',email='a@b.c',role='student',name='A',timezone='Asia/Kolkata',token='t',db=dbs,profile={})
r=pers.upload_url(sch.UploadUrlIn(filename='notes.pdf',size=40*1024*1024),S1); ok(dbs.storage.log[0][0]=='student-files' and r['path'].startswith('u1/'),'a 40 MB file is accepted and goes to the student bucket')
try: pers.upload_url(sch.UploadUrlIn(filename='big.pdf',size=60*1024*1024),S1); ok(False,'too big')
except HTTPException as ex: ok(ex.status_code==422,'a 60 MB file is refused (limit 50 MB)')
dbs.t['notes']=[{'user_id':'u1','size':1010*1024*1024}]
try: pers.upload_url(sch.UploadUrlIn(filename='more.pdf',size=30*1024*1024),S1); ok(False,'quota')
except HTTPException as ex: ok(ex.status_code==422 and 'Storage full' in ex.detail and '1024 MB' in ex.detail,'student quota (1 GB) is enforced')
import app.config as cfgm
ok([cfgm.quota_mb_for(r) for r in ('student','teacher','general')]==[1024,2048,512],'quotas per mode: student 1 GB, teacher 2 GB, general 512 MB')
try: pers.save_file_meta(sch.FileMetaIn(path='u1/x-a.pdf',title='Bill',category='Bill'),S1); ok(False,'category')
except HTTPException as ex: ok(ex.status_code==422,'a student account cannot store bill copies')
G=auth.CurrentUser(id='g1',email='g@b.c',role='general',name='G',timezone='Asia/Kolkata',token='t',db=DBS(),profile={})
ok(pers.save_file_meta(sch.FileMetaIn(path='g1/x-bill.pdf',title='Electricity',category='Bill',size=1000),G) is not None,'a general account can store bill copies')

# reminders: the scheduler creates a notification and an email, once
fdb=DB(); fu=auth.CurrentUser(id='u9',email='a@b.c',role='student',name='A',timezone='Asia/Kolkata',token='t',db=fdb,profile={})
ev=data.create_event(fu,{'title':'Viva','type':'Class','date':tomorrow,'start_time':'10:00','end_time':'11:00','remind_minutes':30})
fdb.t['profiles']=[{'id':'u9','name':'A','email_notify':True,'notify_email':'a@college.edu'}]
sent=[]; fake_mail=lambda to,subj,body:(sent.append((to,subj)) or (True,None))
later=datetime.now(timezone.utc)+timedelta(days=3)
n=sched.process_due_reminders(fdb,fake_mail,later); ok(n==1 and len(fdb.t['notifications'])==1 and sent and sent[0][0]=='a@college.edu','scheduler: due reminder -> in-app notification + email')
n2=sched.process_due_reminders(fdb,fake_mail,later); ok(n2==0 and len(sent)==1,'the same reminder is never delivered twice')

print('\n%d check(s) failed'%len(FAILS) if FAILS else '\nAll checks passed')
sys.exit(1 if FAILS else 0)
