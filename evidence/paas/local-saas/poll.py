import sys,time,threading,urllib.request,collections
url,secs=sys.argv[1],float(sys.argv[2]); res=[]; t0=time.time()
def one(t):
    try:
        with urllib.request.urlopen(url,timeout=5) as r: r.read(); k=r.status
    except Exception as e: k=getattr(e,'code',type(e).__name__)
    res.append((round(t-t0,1),k))
while time.time()-t0<secs:
    threading.Thread(target=one,args=(time.time(),)).start(); time.sleep(.1)
time.sleep(5.5); print(len(res),collections.Counter(k for _,k in res)); bad=sorted(r for r in res if r[1]!=200); print(bad[:3],bad[-3:])
