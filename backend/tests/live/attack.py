"""Black-box attacks against a real running server. usage (from the project root): python backend/tests/live/attack.py ."""
import os, subprocess, sys, time, threading, httpx, sqlite3, tempfile
root=sys.argv[1]; db=tempfile.mktemp(); B='http://127.0.0.1:8765'
env=dict(os.environ, OLLAMA_URL='http://127.0.0.1:11999', DATABASE_URL=f'sqlite:///{db}')
fake=subprocess.Popen([sys.executable,os.path.join(os.path.dirname(os.path.abspath(__file__)),'fake_ollama.py')])
srv=subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--port','8765','--log-level','critical'],cwd=root+'/backend',env=env)
def res(name,bad,info): print(f"{'VULNERABLE/BROKEN' if bad else 'ok               '} | {name} | {info}")
try:
    for _ in range(60):
        try: httpx.get(B+'/api/v1/health'); break
        except Exception: time.sleep(.2)
    A=B+'/api/v1/conversations'
    new=lambda: httpx.post(A).json()['id']
    c=new(); httpx.post(f'{A}/{c}/messages',json={'content':'SECRET plan'})
    r=httpx.get(f'{A}/{c}/messages',headers={'Host':'evil.example'}); res('DNS rebinding reads chats',r.status_code==200,r.status_code)
    r=httpx.post(A,headers={'Origin':'https://evil.example','Sec-Fetch-Site':'cross-site'}); res('CSRF: foreign site creates chat',r.status_code==200,r.status_code)
    r=httpx.post(f'{A}/{c}/messages',content=b'{"content":"injected by evil site"}',headers={'Origin':'https://evil.example'}); res('CSRF: foreign site injects message (no content-type)',r.status_code==200,r.status_code)
    h=httpx.get(B+'/chat.html').headers; res('clickjacking / no CSP','content-security-policy' not in h,h.get('content-security-policy','none')[:40])
    res('API docs exposed',httpx.get(B+'/docs').status_code==200,'')
    r=httpx.get(B+'/%2e%2e/backend/app/config.py'); res('path traversal',r.status_code==200,r.status_code)
    r=httpx.post(f'{A}/{new()}/messages',json={'content':'   \n  '}); res('blank message accepted',r.status_code==200,r.status_code)
    r=httpx.get(f'{A}/{10**30}/messages'); res('huge id crashes server',r.status_code>=500,r.status_code)
    r=httpx.post(f'{A}/{new()}/messages',content=b'{"content":"\\ud800"}',headers={'content-type':'application/json'}); res('lone surrogate crashes server',r.status_code>=500,r.status_code)
    # delete while a reply is streaming, then open a new chat
    v=new()
    with httpx.stream('POST',f'{A}/{v}/messages',json={'content':'slow PRIVATE'},timeout=20) as s:
        it=s.iter_raw(); next(it); d=httpx.delete(f'{A}/{v}').status_code
        for _ in it: pass
    time.sleep(.5); n=new(); m=httpx.get(f'{A}/{n}/messages').json()
    res('deleted chat leaks into new chat',bool(m),f'delete={d} old_id={v} new_id={n} leaked={len(m)}')
    # two sends at once on one chat
    k=new(); codes=[]
    ts=[threading.Thread(target=lambda i=i: codes.append(httpx.post(f'{A}/{k}/messages',json={'content':f'slow {i}'},timeout=20).status_code)) for i in (1,2)]
    for t in ts: t.start(); time.sleep(.2)
    for t in ts: t.join()
    roles=[m['role'] for m in httpx.get(f'{A}/{k}/messages').json()]
    res('concurrent sends scramble history',roles[:2]==['user','user'],f'{sorted(codes)} {roles}')
    # client hangs up mid reply
    g=new()
    with httpx.stream('POST',f'{A}/{g}/messages',json={'content':'slow bye'},timeout=20) as s: next(s.iter_raw())
    time.sleep(5); roles=[m['role'] for m in httpx.get(f'{A}/{g}/messages').json()]
    res('disconnect loses reply record',roles!=['user','assistant'],roles)
finally: srv.kill(); fake.kill()
