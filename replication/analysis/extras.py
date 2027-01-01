"""Compute summaries from run-level inputs. No reference files are used here."""
from common import *
import random, statistics as st, itertools, collections, json
from cpu import groups,result
from recycling import family
tests=family()
write("S5-recycling",tests)
from statistics import median as M
a=read('main-936')
c=[u for u in a if u['stage']=='C']
pilot=read('pilot')
mix=['100/0','80/20','50/50','0/100']
stacks=['php','go','rust']
rates=[100,400,800,1600,3200]
def flag(x):return x['client_review_required']=='True'
def passed(x):return x['slo_pass']=='True'
def group(k,i,t):
    g=sorted([x for x in c if x['stack']==k and f'W{i}' in x['cell'] and int(x['rate'])==t],key=lambda x:int(x['rep']))
    assert [int(x['rep']) for x in g]==list(range(1,13))
    return g
def act(x):
    return [j for j in ['read','write','ping'] if float(x[j+'_scheduled'])]
def decide(x,d=200,limit=.01):
    return all(float(x[f'{j}_attainment_{d}'])>=.95 and float(x[j+'_failure_fraction'])<=limit for j in act(x))
for u in c:
    assert decide(u)==passed(u)
    assert int(u['scheduled'])==sum(int(float(u[k+'_scheduled'])) for k in act(u))
ops=[]
for x in c:
    for j in act(x):
        n,b,s,h,q=[int(float(x[j+'_'+z])) for z in ['scheduled','started','successful','timely_200','dropped']]
        assert n>=b>=s>=h>=0 and n-b>=q
        ops.append(dict(stack=x['stack'],cell=x['cell'],rep=x['rep'],operation=j,scheduled=n,dropped=q,unstarted=n-b,started_without_success=b-s,late_success=s-h,timely_success=h,pass_slo=h/n>=.95 and (n-s)/n<=.01))
write('C-operations',ops)
write('C-decisions',[dict(stack=x['stack'],cell=x['cell'],rep=x['rep'],min_timely=min(float(x[j+'_attainment_200']) for j in act(x)),max_unsuccessful=max(float(x[j+'_failure_fraction']) for j in act(x)),pooled_unsuccessful=x['failure_fraction'],timely_only=all(float(x[j+'_attainment_200'])>=.95 for j in act(x)),failure_only=all(float(x[j+'_failure_fraction'])<=.01 for j in act(x)),joint=decide(x),pooled=float(x['attainment_200'])>=.95 and float(x['failure_fraction'])<=.01,review=x['client_review_required']) for x in c])
scores=[]
for w in [4,8,16,32]:
    g=[x for x in pilot if x['stage']=='A-tune' and int(x['workers'])==w and not flag(x)]
    score=st.mean(med([x for x in g if int(x['rate'])==rate],'attainment_200') for rate in [100,400])
    scores.append(dict(workers=w,n=len(g),score=score,p95=med(g,'read_success_p95_ms')))
write('pilot-tuning',scores)
assert min(scores,key=lambda x:(-x['score'],x['p95'],x['workers']))['workers']==8
def label(k):return k.upper() if k=='php' else k.title()
b=list(csv.DictReader(open(outdir/'T3-runs.csv')))
save_table('T3',['Operation','Implementation','Successful RPS','p95 (ms)','Flagged / 12'],[[x['endpoint'].title(),label(x['stack']),round(float(x['rps']),1),round(float(x['p95']),2),x['flags']] for x in b])
brackets=[]
allchecks=[]
for k in stacks:
    for i,w in enumerate(mix,1):
        line=[label(k),w]
        for d in [100,200,500]:
            lo=hi='—'
            for rate in rates:
                runs=group(k,i,rate)
                p=sum(decide(u,d) for u in runs)
                num=str(rate)+('†' if any(int(x['dropped_iterations']) for x in runs) else '')
                if p>=10:lo=num
                else:
                    hi=num
                    break
            line.append(lo+' / '+hi)
        brackets.append(line)
save_table('T4',['Implementation','Read/write','100 ms','200 ms','500 ms'],brackets)
table5=[]
for i,w in enumerate(mix,1):
    g=group('php',i,800)
    table5.append([w,f"{med(g,'goodput_200_rps'):.1f}",*[sum(decide(u,200,f) for u in g) for f in [.005,.01,.02,.05]],sum(float(u['attainment_200'])>=.95 and float(u['failure_fraction'])<=.01 for u in g),sum(int(x['dropped_iterations'])>0 for x in g)])
save_table('T5',['Read/write','Goodput (RPS)','0.5%','1%','2%','5%','Pooled','Drops'],table5)
e=read('extension')
s1=[]
assert len(read('gate'))==8 and all(float(x['peak_process_pct'])<320 and int(x['drops'])==0 and int(x['started'])>=.99*144000 for x in read('gate'))
for k in ['go','rust']:
    for i,w in enumerate(mix,1):
        g=[x for x in e if x['stack']==k and x['workload'].startswith('W'+str(i))]
        assert len(g)==12 and all(decide(x) and passed(x) for x in g)
        clean=[x for x in g if float(x['client_peak_cpu_pct'])<320 and x['client_memory_pressure']=='False' and not int(x['dropped_iterations'])]
        s1.append([label(k),w,f"{sum(map(passed,g))}/12",12-len(clean),sum(int(x['dropped_iterations']) for x in g),f"{sum(map(passed,clean))}/{len(clean)}",round(med(g,'goodput_200_rps'),2)])
save_table('S1',['Stack','Read/write','Passes','Review','Drops','Retained','Goodput (RPS)'],s1)
# Difference intervals use the original Python random stream reset per contrast.
# The ratio plot has its own NumPy stream in plots.py.
def contrast(v):
    rng=random.Random(20261223)
    b=sorted(M(rng.choices(v,k=len(v))) for _ in range(5000))
    def pct(q):
        t=q*(len(b)-1)
        i=int(t)
        return b[i]+(b[i+1]-b[i])*(t-i)
    return M(v),pct(.025),pct(.975)
diff=[]
for i,w in enumerate(mix,1):
    for rate in rates:
        g=group('go',i,rate)
        h=group('rust',i,rate)
        for metric in ['total_cpu_ms_per_success','app_memory_mean_mib']:
            v=[float(x[metric])-float(y[metric]) for x,y in zip(g,h)]
            m,l,u=contrast(v)
            diff.append(dict(mix=w,rate=rate,metric=metric,delta=m,lo=l,hi=u,flagged=sum(flag(x) or flag(y) for x,y in zip(g,h))))
write('resource-differences',diff)
s4=[]
for x in read('double'):
    prev=next(y for y in c if (x['cell'],x['stack'],x['rep'])==(y['cell'],y['stack'],y['rep']))
    assert decide(x)==passed(x)
    s4.append(dict(condition=x['cell'],stack=x['stack'],rep=x['rep'],original=int(passed(prev)),double=int(passed(x)),drop_before=prev['dropped_iterations'],drop_after=x['dropped_iterations']))
write('S4-VU',s4)
t8=[]
for tag,vus,cpus in [('original_2cpu_150vu',150,2),('1cpu_300vu',300,1),('2cpu_300vu',300,2)]:
    g=result['groups'][tag]
    t8.append([cpus,vus,round(g['success_rps'],2),round(g['read_success_p95_ms'],2),round(M(100*x['dropped_iterations']/x['scheduled'] for x in groups[tag].values()),2)])
save_table('T8',['Application vCPUs','VUs','Successful RPS (both operations)','Read p95 (ms)','Dropped (%)'],t8)
t9=[]
for k,name in [('cpu','2 vs 1 vCPU, 300 VUs'),('vu','300 vs 150 VUs, historical')]:
    x=result['paired'][k]['success_rps']
    t9.append([name,'500 reads + 500 writes/s',round(x['median_delta'],2),' to '.join(str(round(f,2)).replace('-','−') for f in x['ci95']),'—'])
for x in tests:
    if x['metric']=='success_rps':
        t9.append([str(x['limit'])+' vs 500',x['workload'].replace('W3_balanced','50/50'),round(x['delta'],2),str(round(x['lo'],2))+' to '+str(round(x['hi'],2)),round(x['holm'],3)])
save_table('T9',['Contrast','Workload','Change (RPS)','95% interval','Holm p'],t9)
rows=[]
for name,values in [('pilot',pilot),('generator',read('generator')),('study',a),('vu2',read('double')),('cpu',read('cpu')),('extension',e),('recycling',read('recycling'))]:
    by=collections.defaultdict(list)
    for x in values:
        by[x['stack'],x['cell']].append(x)
    for (k,cell),g in sorted(by.items()):
        rows.append(dict(series=name,stack=k,cell=cell,n=len(g),passes=sum(map(passed,g)),flags=sum(map(flag,g)),reviews_cpu=sum(x['client_cpu_pressure']=='True' for x in g),drops=sum(int(x['dropped_iterations']) for x in g),median_rps=med(g,'success_rps'),peak_client=max(float(x['client_peak_cpu_pct']) for x in g)))
write('cell-summary',rows)
changes=[]
for t in [800,1600,3200]:
    u=[x for x in s4 if x['stack']=='php' and x['condition'].endswith('_'+str(t))]
    for key in ['drop_before','drop_after']:
        original=[x for x in c if x['stack']=='php' and int(x['rate'])==t and x['cell'] in {v['condition'] for v in u}]
        denom=sum(int(x['scheduled']) for x in (original if key=='drop_before' else read('double')) if x['cell'] in {v['condition'] for v in u} and x['stack']=='php')
        drops=sum(int(x[key]) for x in u)
        changes.append(dict(rate=t,pool=key,n=len(u),scheduled=denom,drops=drops,pooled_pct=100*drops/denom))
write('vu-pooled',changes)
groups_out=[]
for key,g in groups.items():
    for rep,u in sorted(g.items()):
        groups_out.append(dict(condition=key.replace('_','').replace('original','').replace('vu',''),rep=rep,rps=u['success_rps'],p95=u['read_success_p95_ms'],drops=int(u['dropped_iterations'])))
write('F6',groups_out)
diagnostics=[]
for cell in sorted(set(u['cell'] for u in c)):
    g=[u for u in c if u['cell']==cell]
    for k in stacks:
        gg=[u for u in g if u['stack']==k]
        diagnostics.append(dict(cell=cell,stack=k,success_rps=med(gg,'success_rps'),read_rps=med(gg,'read_success_rps'),write_rps=med(gg,'write_success_rps'),flags=sum(map(flag,gg)),passes=sum(map(passed,gg)),cpu=med(gg,'total_cpu_ms_per_success'),memory=med(gg,'app_memory_mean_mib')))
write('rates-C',diagnostics)
