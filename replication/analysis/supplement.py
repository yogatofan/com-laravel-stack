"""Generate readable supplemental tables. The longer data files retain all digits."""
from common import *
from collections import defaultdict
def get(f):
    with open(outdir/(f+'.csv')) as src:return list(csv.DictReader(src))
def fmt(x):return f"{float(x):.4g}"
s2=[]
for stack in ('php','go','rust'):
    for mix in ['100/0','80/20','50/50','0/100']:
        g=[r for r in get('S2-sensitivity') if r['stack']==stack and r['mix']==mix and r['rps']=='800' and r['deadline_ms']=='200']
        g.sort(key=lambda r:float(r['unsuccessful_limit']))
        assert len(g)==4
        s2.append([stack.upper() if stack=='php' else stack.title(),mix,g[1]['read_primary'] or '—',g[1]['write_primary'] or '—',*[r['passes'] for r in g],g[1]['pooled_primary_passes']])
save_table('S2',['Stack','Mix','Read','Write','0.5%','1%','2%','5%','Pooled'],s2)
s3=[]
for x in get('S3-resource-pairs'):
    k,h=x['numerator'],x['denominator']
    if (k,h) in [('php','go'),('php','rust'),('go','rust')]:
        s3.append([x['rate'],x['mix'],'PHP' if k=='php' else k.title(),h.title(),x['n'],format(float(x['cpu_ratio']),'.3f'),format(float(x['memory_ratio']),'.3f')])
save_table('S3',['RPS','Mix','Numerator','Denominator','n','CPU ratio','Memory ratio'],s3)
by=defaultdict(list)
for row in get('S4-VU'):
    by[row['condition'],row['stack']].append(row)
s4=[]
for name in sorted(set(n for n,k in by),key=lambda v:(int(v.split('_')[-1]),v)):
    line=[name.split('_')[-1],['100/0','80/20','50/50','0/100'][int(name.split('_')[1][1])-1]]
    for k in ['php','go','rust']:
        g=by[name,k]
        assert len(g)==12
        line.append(' / '.join(str(sum(int(x[h]) for x in g)) for h in ('original','double')))
    s4.append(line)
save_table('S4',['RPS','Mix','PHP','Go','Rust'],s4)
s5=[[r['workload'].replace('W3_balanced','50/50'),r['metric'].replace('_',' '),r['limit'],fmt(r['delta']),fmt(r['lo'])+' to '+fmt(r['hi']),fmt(r['p']),fmt(r['holm'])] for r in get('S5-recycling')]
save_table('S5',['Workload','Metric','Limit','Change','95% interval','Raw p','Holm p'],s5)
assert [len(x) for x in (s2,s3,s4,s5)]==[12,27,10,24]
lines=['# Regenerated empirical tables','Numeric results from data only. T1 is a literature synthesis. T2 is a protocol description. See pilot-tuning.csv and data/environment.json for the empirical controls.']
for k in ['T3','T4','T5','T6','T7-read','T8','T9','S1','S2','S3','S4','S5']:
    grid=get(k)
    lines+=['## '+k,'| '+' | '.join(grid[0])+' |','|'+'---|'*len(grid[0])]+['| '+' | '.join(v.values())+' |' for v in grid]
    lines.append('')
(outdir/'tables.md').write_text('\n'.join(lines)+'\n')
