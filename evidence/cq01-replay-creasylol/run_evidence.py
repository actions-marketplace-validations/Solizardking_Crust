import subprocess,json,random,hashlib,os,time,statistics,platform,sys
from pathlib import Path
CQ=Path.home()/"workspace/bounties/cq01/evidence/cq"; JQ="/usr/bin/jq"; OUT=Path.home()/"workspace/bounties/cq01/evidence"
def run(cmd):
 b=time.perf_counter(); p=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE); out,err=p.communicate(); wall=time.perf_counter()-b
 # RSS unavailable after communicate; use wait4 in bench separately
 return p.returncode,out.decode(),err.decode(),wall
# fresh seeded
rng=random.Random(20261226); cases=[]
for i in range(500):
 n=rng.randrange(0,50); vals=[rng.choice([0,1,9,10,9999,10**12,2**53-1]) if rng.random()<.1 else rng.randrange(10000) for _ in range(n)]
 if sum(vals)>=2**53: vals=[0]
 cases.append(vals)
cases += [[],[0],[2**53-1],[2**53-2,1],[2**53-1,1],[9007199254740992]]
res={"seed":20261226,"cases":len(cases),"accepted":0,"refused":0,"jq_agree":0,"disagreements":[]}
for vals in cases:
 p=OUT/"case.json"; p.write_text(json.dumps(vals,separators=(",",":")))
 rc,out,err,_=run([str(CQ),"add",str(p)]); want=None if any(v>=2**53 for v in vals) or sum(vals)>=2**53 else ("null\n" if not vals else f"{sum(vals)}\n")
 if want is None:
  res["refused"]+=1
  if rc!=2 or out: res["disagreements"].append([vals[:5],rc,out])
 else:
  res["accepted"]+=1
  rc2,out2,err2,_=run([JQ,"add",str(p)])
  if out==want and out2==want: res["jq_agree"]+=1
  else: res["disagreements"].append([vals[:5],want,out,out2])
(OUT/"fresh.json").write_text(json.dumps(res,indent=2))
print(res)
# benchmark wait4 RSS
def bench(cmd,want):
 b=time.perf_counter(); p=subprocess.Popen(cmd,stdout=subprocess.PIPE); out=p.stdout.read(); _,status,u=os.wait4(p.pid,0); wall=time.perf_counter()-b; p.returncode=os.waitstatus_to_exitcode(status)
 assert p.returncode==0 and out==want,(cmd,out,want)
 return {"cpu_ms":round(1000*(u.ru_utime+u.ru_stime),3),"wall_ms":round(1000*wall,3),"peak_rss_kib":u.ru_maxrss}
result={"machine":{"os":platform.platform(),"arch":platform.machine(),"cpu":next(l.split(':')[1].strip() for l in Path('/proc/cpuinfo').read_text().splitlines() if l.startswith('model name')),"cores":os.cpu_count(),"memory_gib":7.8,"python":sys.version.split()[0],"jq":"1.7","zig":"0.15.2","bazel":"not used; native build.py uses pinned Zig ThinLTO, no Bazel in pinned candidate build path"},"rounds":25,"fixtures":[]}
for size in [100000,1000000]:
 rng=random.Random(20261225); data=[rng.randrange(10000) for _ in range(size)]; p=OUT/f"fixture-{size}.json"; p.write_text(json.dumps(data,separators=(",",":"))+"\n"); want=f"{sum(data)}\n".encode()
 tools={"cq-native":[str(CQ),"add",str(p)],"jq":[JQ,"add",str(p)]}; rows={k:[] for k in tools}
 for k in tools: bench(tools[k],want)
 for i in range(25):
  order=list(tools); random.Random(i).shuffle(order)
  for k in order: rows[k].append(bench(tools[k],want))
 summ={}
 for k,v in rows.items():
  summ[k]={m:{"median":round(statistics.median(x[m] for x in v),3),"q1":round(statistics.quantiles([x[m] for x in v],n=4)[0],3),"q3":round(statistics.quantiles([x[m] for x in v],n=4)[2],3),"min":min(x[m] for x in v),"max":max(x[m] for x in v)} for m in ["cpu_ms","wall_ms","peak_rss_kib"]}
  summ[k]["samples"]=v
 result["fixtures"].append({"items":size,"bytes":p.stat().st_size,"sha256":hashlib.sha256(p.read_bytes()).hexdigest(),"expected":sum(data),"implementations":summ})
 print(size,summ["cq-native"]["cpu_ms"],summ["jq"]["cpu_ms"])
(OUT/"benchmark.json").write_text(json.dumps(result,indent=2))
