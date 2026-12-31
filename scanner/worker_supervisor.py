"""Continuous app-task registry. No one-shot tasks, orders or provider changes.

Doctor may restart an existing task that finished or crashed, with cooldown.
An intentional cancellation or missing task reference is reported, not revived.
Existing live tasks are never replaced or duplicated. Read-only status is
separate from a successful heartbeat or evidence of actual useful work.
"""
import asyncio
import time
VERSION="continuous-workers-v1"
COOLDOWN=120

def _registry(state):
    reg=getattr(state,"hazway_continuous_workers",None)
    if not isinstance(reg,dict):
        reg={};state.hazway_continuous_workers=reg
    return reg

def _enabled(row):
    try:return bool(row["enabled"]())
    except Exception:return False

def start(S,name,factory,enabled=lambda:True):
    """Register only tasks explicitly started by the existing app lifecycle."""
    state=S.app.state;reg=_registry(state)
    reg[name]={"factory":factory,"enabled":enabled,"restart_at":None,"restarts":0}
    task=getattr(state,name,None)
    if task is not None and not task.done():return task
    task=asyncio.create_task(factory());setattr(state,name,task);return task

def recover(S,now=None):
    state=S.app.state;reg=getattr(state,"hazway_continuous_workers",{}) or {}
    stamp=time.time() if now is None else now;restarted=[]
    for name,row in reg.items():
        if not _enabled(row):continue
        task=getattr(state,name,None)
        if task is None or not task.done() or task.cancelled():continue
        last=row.get("restart_at")
        if last is not None and stamp-last<COOLDOWN:continue
        try:task.exception()
        except (Exception,asyncio.CancelledError):pass
        try:
            replacement=asyncio.create_task(row["factory"]())
        except Exception:continue
        setattr(state,name,replacement);row["restart_at"]=stamp;row["restarts"]+=1
        restarted.append(name)
    return restarted

def status(S):
    state=getattr(getattr(S,"app",None),"state",None)
    reg=getattr(state,"hazway_continuous_workers",{}) or {}
    workers={};faults=[]
    for name,row in reg.items():
        task=getattr(state,name,None)
        if not _enabled(row):value="disabled"
        elif task is None:value="missing"
        elif not task.done():value="running"
        elif task.cancelled():value="cancelled"
        else:value="stopped"
        workers[name]={"state":value,"restart_count":row.get("restarts",0),"last_restart_at":row.get("restart_at")}
        if value in ("missing","cancelled","stopped"):faults.append(name)
    return {"version":VERSION,"registered":len(workers),"running":sum(x["state"]=="running" for x in workers.values()),
            "faults":faults,"workers":workers,"scope":"Continuous task state only; restart does not prove new data or successful decisions. One-shot tests excluded."}
