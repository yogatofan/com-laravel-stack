import random,statistics as stats,json
from common import read,write,outdir
raw=read('cpu')
def collect(tag):
 rows=([u for u in read('main-936') if u['stage']=='D' and u['stack']=='php' and u['cell'].endswith('w500')] if tag=='base' else [x for x in raw if x['cell']=='D_php_cpu'+tag])
 assert len(rows)==12
 return {int(x['rep']):x for x in rows}
groups={'original_2cpu_150vu':collect('base'),'1cpu_300vu':collect('1'),'2cpu_300vu':collect('2')}
rng=random.Random(2412)
fields=['success_rps','read_success_rps','write_success_rps','read_success_p95_ms','read_success_p99_ms','write_success_p95_ms','app_cpu_mean_cores','db_cpu_mean_cores','client_peak_cpu_pct','dropped_iterations']
for cohort in groups.values():
    assert set(cohort)==set(range(1,13))
    for x in cohort.values():
        for k in fields+['scheduled']:
            x[k]=float(x[k])
        for k in ['slo_pass','client_cpu_pressure','client_memory_pressure']:
            x[k]=x[k]=='True'
result={'groups':{},'paired':{}}
for tag, rows in groups.items():
    a=list(rows.values())
    result['groups'][tag]={**{k:stats.median(r[k] for r in a) for k in fields},'slo_pass':sum(r['slo_pass'] for r in a),'k6_pressure':sum(r['client_cpu_pressure'] or r['client_memory_pressure'] for r in a),'pooled_drop_pct':100*sum(r['dropped_iterations'] for r in a)/sum(r['scheduled'] for r in a)}
for label,x,y in [('cpu','1cpu_300vu','2cpu_300vu'),('vu','original_2cpu_150vu','2cpu_300vu')]:
    report={}
    for k in fields:
        diffs=[groups[y][i][k]-groups[x][i][k] for i in range(1,13)]
        sims=sorted(stats.median(rng.choices(diffs,k=12)) for _ in range(10000))
        report[k]={'median_delta':stats.median(diffs),'ci95':[sims[249],sims[9749]]}
    result['paired'][label]=report

(outdir/'cpu-analysis.json').write_text(json.dumps(result,indent=2)+'\n')
write('cpu-contrasts',[dict(contrast=l,metric=k,change=w['median_delta'],low=w['ci95'][0],high=w['ci95'][1]) for l,j in result['paired'].items() for k,w in j.items()])
