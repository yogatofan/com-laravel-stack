from pathlib import Path
import csv,statistics as s,collections,json,re,shutil,zipfile,subprocess
import os
root=Path(os.environ['SPE_DATA_ROOT']).resolve()
r=root/'derived'
r.mkdir(exist_ok=True)
def read(f):return list(csv.DictReader(open(f)))
def write(name,rows):
 with open(r/(name+'.csv'),'w',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]))
  w.writeheader()
  w.writerows(rows)
def table(name,h,rows):
 write(name,[dict(zip(h,row)) for row in rows])
 return '\n'.join('| '+' | '.join(map(str,z))+' |' for z in [h,['---']*len(h),*rows])
a=read(root/'data/main-936.csv')
C=[u for u in a if u['stage']=='C']
M=s.median
mix=['100/0','80/20','50/50','0/100']
st=['php','go','rust']
def group(k,i,t):
 return sorted([u for u in C if u['stack']==k and 'W'+str(i) in u['cell'] and int(u['rate'])==t],key=lambda u:int(u['rep']))
def ops(u):return [j for j in ['read','write'] if float(u[j+'_scheduled'])]
def decision(u,t=200,b=.01):
 return all(float(u[f'{j}_attainment_{t}'])>=.95 and float(u[j+'_failure_fraction'])<=b for j in ops(u))
def flag(u):return u['client_review_required']=='True'
def med(g,k):return M(float(u[k]) for u in g)
def pooled(u):return float(u['attainment_200'])>=.95 and float(u['failure_fraction'])<=.01
assert len(C)==720 and all(decision(u)==pooled(u)==(u['slo_pass']=='True') for u in C)
audit=[]
resource=[]
clean=[]
for k in st:
 for i,w in enumerate(mix,1):
  for t in [100,400,800,1600,3200]:
   g=group(k,i,t)
   assert len(g)==12
   for d in [100,200,500]:
    for b in [.005,.01,.02,.05]:
     n=sum(decision(u,d,b) for u in g)
     audit.append(dict(stack=k,mix=w,rps=t,deadline_ms=d,unsuccessful_limit=b,passes=n,pooled_primary_passes=sum(pooled(x) for x in g),read_primary=sum(float(x['read_attainment_200'])>=.95 and float(x['read_failure_fraction'])<=.01 for x in g) if i!=4 else '',write_primary=sum(float(x['write_attainment_200'])>=.95 and float(x['write_failure_fraction'])<=.01 for x in g) if i!=1 else '',**{'pass_at_'+str(z):n>=z for z in [9,10,11,12]}))
write('S2-sensitivity',audit)
for t in [100,400,800]:
 for i,w in enumerate(mix,1):
  gs=[group(k,i,t) for k in st]
  if min(sum(map(decision,g)) for g in gs)<10:continue
  good=[z for z in zip(*gs) if all(decision(u) and not flag(u) for u in z)]
  def fmt(g):return f"{med(g,'total_cpu_ms_per_success'):.3f} / {med(g,'app_memory_mean_mib'):.1f}"
  resource.append([t,w,*map(fmt,gs),'/'.join(str(sum(map(flag,g))) for g in gs),len(good)])
  for k,g in zip(st,gs):
   h=[u for u in g if not flag(u) and decision(u)]
   for l,j in zip(st,gs):
    if k==l:continue
    pairs=[(x,y) for x,y in zip(g,j) if decision(x) and decision(y) and not flag(x) and not flag(y)]
    clean.append(dict(rate=t,mix=w,numerator=k,denominator=l,n=len(pairs),cpu_ratio=M(float(x['total_cpu_ms_per_success'])/float(y['total_cpu_ms_per_success']) for x,y in pairs),memory_ratio=M(float(x['app_memory_mean_mib'])/float(y['app_memory_mean_mib']) for x,y in pairs)))
write('S3-resource-pairs',clean)
write('T6',[dict(zip(['RPS','Read/write','PHP','Go','Rust','Flags','Clean blocks'],v)) for v in resource])

import random
drows=[]
for k in st:
 for w in [125,500]:
  def dg(w):return sorted([u for u in a if u['stage']=='D' and u['stack']==k and u['cell'].endswith('w'+str(w))],key=lambda u:int(u['rep']))
  h=dg(w)
  row=[k.upper() if k=='php' else k.title(),w,sum(x['slo_pass']=='True' for x in h),sum(map(flag,h))]
  for key in ['read_success_p95_ms','read_success_rps']:
   v=[float(x[key])-float(y[key]) for x,y in zip(h,dg(0))]
   rng=random.Random(20261223)
   bs=sorted(M(rng.choices(v,k=12)) for _ in range(5000))
   row.append(f'{M(v):.3f} [{bs[124]:.3f}, {bs[4874]:.3f}]')
  drows.append(row)
write('T7-read',[dict(zip(['Stack','Added writes/s','Passes','Runs with drops','Δ read p95 (ms)','Δ successful reads/s'],row)) for row in drows])
