"""Owner-scoped notebook adapter using AgentScope Task objects and native tools."""
import asyncio,json,uuid
from agentscope.state import AgentState,Task
from agentscope.tool._task import TaskCreate,TaskGet,TaskList,TaskUpdate
from system_clock import stamp,absolute

def table(db):
    db.execute("CREATE TABLE IF NOT EXISTS notebook_state(owner TEXT PRIMARY KEY, tasks TEXT NOT NULL)")

def load(db,owner):
    table(db)
    state=AgentState()
    row=db.execute("SELECT tasks FROM notebook_state WHERE owner=?",(owner,)).fetchone()
    if row:
        state.tasks_context.tasks.extend(Task.model_validate(t) for t in json.loads(row[0]))
    return state

def persist(db,owner,state):
    data=json.dumps([t.model_dump(mode="json") for t in state.tasks_context.tasks],ensure_ascii=False)
    if len(data.encode())>512000:raise ValueError("notebook capacity")
    db.execute("INSERT INTO notebook_state VALUES (?,?) ON CONFLICT(owner) DO UPDATE SET tasks=excluded.tasks",(owner,data))

def text(value,limit):
    if not isinstance(value,str) or not value.strip() or len(value.encode())>limit:
        raise ValueError("invalid notebook text")
    return value.strip()

def status(t):
    return "cancelled" if t.metadata.get("cancelled_at") else t.state

def view(t,full=True):
    out={"id":t.id,"subject":t.subject,"status":status(t),"created_at":t.created_at,
         "updated_at":t.metadata.get("updated_at"),"completed_at":t.metadata.get("completed_at"),
         "cancelled_at":t.metadata.get("cancelled_at"),"due_at":t.metadata.get("due_at")}
    if full:out["description"]=t.description
    return out

def find(state,task_id):
    t=next((t for t in state.tasks_context.tasks if t.id==task_id),None)
    if t is None:raise ValueError("notebook item not found")
    return t

async def native(cls,state,**kwargs):
    result=await cls().call(_agent_state=state,**kwargs)
    from agentscope.message import ToolResultState
    if result.state==ToolResultState.ERROR:raise ValueError("native task tool failed")
    return result

def read(db,owner,args):
    state=load(db,owner)
    action=args.get("action")
    if action=="get" and set(args)=={"action","id"}:
        t=find(state,args["id"])
        asyncio.run(native(TaskGet,state,task_id=t.id))
        return view(t)
    if action!="list" or set(args)-{"action","offset"}:raise ValueError("invalid notebook read")
    off=args.get("offset",0)
    if type(off)is not int or not 0<=off<=500:raise ValueError("invalid offset")
    asyncio.run(native(TaskList,state))
    items=state.tasks_context.tasks
    return {"items":[view(t,False) for t in items[off:off+10]],"next_offset":off+10 if off+10<len(items) else None}

def write(db,owner,args):
    state=load(db,owner);action=args.get("action");now=stamp()
    if action=="create":
        if set(args)-{"action","subject","description","due_at"} or len(state.tasks_context.tasks)>=500:
            raise ValueError("invalid create or notebook capacity")
        sub=text(args.get("subject"),240);desc=text(args.get("description"),2400)
        meta={"updated_at":now}
        if args.get("due_at") is not None:meta["due_at"]=stamp(absolute(args["due_at"]))
        asyncio.run(native(TaskCreate,state,subject=sub,description=desc,metadata=meta))
        t=state.tasks_context.tasks[-1]
        t.id=uuid.uuid4().hex;t.created_at=now
    elif action in ("update","complete","cancel"):
        if set(args)-{"action","id","subject","description","due_at","status"}:
            raise ValueError("invalid notebook update")
        t=find(state,args.get("id"))
        if status(t)=="cancelled":raise ValueError("cancelled item")
        if action!="update" and set(args)!={"action","id"}:raise ValueError("invalid terminal action")
        fields={}
        meta={"updated_at":now}
        if action=="complete":
            fields["status"]="completed";meta["completed_at"]=now
        elif action=="cancel":
            meta["cancelled_at"]=now
        else:
            if "subject" in args:fields["subject"]=text(args["subject"],240)
            if "description" in args:fields["description"]=text(args["description"],2400)
            if "due_at" in args:meta["due_at"]=stamp(absolute(args["due_at"])) if args["due_at"] is not None else None
            if "status" in args:
                if args["status"] not in ("pending","in_progress"):raise ValueError("invalid status")
                fields["status"]=args["status"];meta["completed_at"]=None
        asyncio.run(native(TaskUpdate,state,task_id=t.id,metadata=meta,**fields))
        t=find(state,t.id)
    else:raise ValueError("invalid notebook action")
    persist(db,owner,state)
    return view(t)



def reference(db,owner,documents,budget=2800):
    """Return bounded relevant current notes, not a semantic equivalence claim."""
    import hashlib
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_state'").fetchone():
        return [],None
    row=db.execute("SELECT tasks FROM notebook_state WHERE owner=?",(owner,)).fetchone()
    if not row:return [],None
    raw=row[0]
    revision=hashlib.sha256(raw.encode()).hexdigest()
    items=[]
    corpus="\n".join(documents.values()).casefold()
    for data in json.loads(raw):
        t=Task.model_validate(data)
        if status(t) not in ("pending","in_progress"):continue
        if not (t.subject.casefold() in corpus or t.description.casefold() in corpus):continue
        item={k:v for k,v in view(t).items() if k in ("id","subject","description","status","due_at","updated_at")}
        if len(json.dumps(items+[item],ensure_ascii=False).encode())<=budget:
            items.append(item)
    return items,revision if items else None

def reference_revision(db,owner):
    import hashlib
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_state'").fetchone():return None
    row=db.execute("SELECT tasks FROM notebook_state WHERE owner=?",(owner,)).fetchone()
    return hashlib.sha256(row[0].encode()).hexdigest() if row else None
