"""Compare regenerated estimates with the independent manuscript release."""
from common import *
from collections import Counter
import math,sys,statistics as s,json,hashlib
ref=root/'reference'
def rows(f):
    with open(f,encoding='utf-8-sig') as src:
        return list(csv.reader(src))
def close(x,y):
    if x==y:return True
    try:return math.isclose(float(x),float(y),abs_tol=1e-10,rel_tol=1e-11)
    except ValueError:return False
def key(g):return tuple(g[:3])
def check(file,other=None):
    a=rows(outdir/(file+'.csv'))
    b=rows(ref/((other or file)+'.csv'))
    assert len(a)==len(b),(file,len(a),len(b))
    if file in ['S4-VU','F6','C-decisions','C-operations']:
        a[1:]=sorted(a[1:]);b[1:]=sorted(b[1:])
    for i,(x,y) in enumerate(zip(a,b)):
        assert len(x)==len(y),(file,i,len(x),len(y))
        for j,(l,t) in enumerate(zip(x,y)):
            assert close(l,t),(file,i,j,l,t)
    return len(a)-1
stats={}
for name,n in {'T3':9,'T4':12,'T5':4,'T6':9,'T7-read':6,'T8':3,'T9':6,'F2-F3':60,'F4':40,'F5':18,'F6':36,'S1':8,'S2-sensitivity':720,'S3-resource-pairs':54,'S4-VU':360,'S5-recycling':24,'C-operations':1080,'C-decisions':720}.items():
    stats[name]=check(name,{'T7-read':'T7'}.get(name))
    assert stats[name]==n
a=read('main-936')
assert Counter(x['stage'] for x in a)=={'B':108,'C':720,'D':108}
for name,n in [('main-936',936),('cpu',24),('recycling',72),('extension',96),('double',360),('pilot',879),('generator',12),('smoke',3),('gate',8)]:
    g=read(name)
    assert len(g)==n and len({(x.get('stack'),x['cell'],x.get('rep'),x.get('php_max_requests')) for x in g})==n,name
assert all(abs((float(x['app_cpu_time_ms'])+float(x['db_cpu_time_ms']))/float(x['successful'])-float(x['total_cpu_ms_per_success']))<1e-8 for x in a if float(x['successful']))
with open(outdir/'resource-differences.csv') as f:
    g=[x for x in csv.DictReader(f) if x['mix']=='50/50' and x['rate']=='3200']
for u,exp,precision in zip(g,[[.169,.166,.173],[-7.73,-8.96,-6.99]],[3,2]):
    assert [round(float(u[k]),precision) for k in ['delta','lo','hi']]==exp
assert len(g)==2
with open(outdir/'vu-pooled.csv') as f:
    assert [round(float(x['pooled_pct']),2) for x in csv.DictReader(f)]==[2.87,3.90,50.27,51.17,75.10,75.43]
assert sum(int(x['dropped_iterations']) for x in read('extension'))==500
for i in range(1,7):
    for ext in ['pdf','svg','png']:assert (outdir/f'F{i}.{ext}').stat().st_size>1024
for f in (root/'inputs.sha256').read_text().splitlines():
    h,k=f.split('  ',1)
    assert hashlib.sha256((root/k).read_bytes()).hexdigest()==h,k
# Supplemental diagnostics and marginal statements in the text.
def results(tag):
    with open(outdir/(tag+'.csv')) as file:return list(csv.DictReader(file))
def series(k):return [x for x in a if x['stage']==k]
def countpass(g):return sum(x['slo_pass']=='True' for x in g)
def num(g,field):return sum(int(float(x[field])) for x in g)
def counted(g,field):return sum(float(x[field])>0 for x in g)
assert sum(x['client_cpu_pressure']=='True' for x in series('B'))==48
assert sum(float(x['client_peak_cpu_pct'])<=320 for x in read('generator'))==1
assert len(read('preflight'))==6 and all(x['passed']=='True' for x in read('preflight'))
assert len(read('gate'))==8
assert len(results('resource-differences'))==40
assert len(results('cpu-contrasts'))==20
assert len(results('pilot-tuning'))==4
assert [sum(1 for x in read('pilot') if x['stage']==phase) for phase in ['A-calibrate','A-tune','A-grid','A-smoke']]==[60,96,720,3]
for k,n in [('php',118),('go',240),('rust',240)]:
    g=[x for x in series('C') if x['stack']==k]
    assert countpass(g)==n
    assert counted(g,'dropped_iterations')==dict(php=133,go=3,rust=0)[k]
    for i,w in enumerate(['100/0','80/20','50/50','0/100'],1):
        for t in [100,400,800,1600,3200]:
            matched=[v for v in g if 'W'+str(i) in v['cell'] and int(v['rate'])==t]
            for x in matched:
                for j in ('read','write'):
                    if int(x[j+'_scheduled']):
                        assert abs(float(x[j+'_failure_fraction'])-(1-int(x[j+'_successful'])/int(x[j+'_scheduled'])))<1e-12
d=[x for x in series('D') if x['stack']=='php' and x['cell'].endswith('w500')]
assert countpass(d)==0 and len(d)==12 and counted(d,'dropped_iterations')==12
assert round(med(d,'read_success_rps'),1)==394.5
assert round(med(d,'read_success_p95_ms'),2)==206.83
for k,base,large,drop in [('php',1,0,120),('rust',120,120,0),('go',120,120,0)]:
    g=[x for x in results('S4-VU') if x['stack']==k]
    assert len(g)==120 and num(g,'original')==base and num(g,'double')==large and counted(g,'drop_after')==drop
assert len(read('recycling'))==72
assert min(int(x['n']) for x in results('S5-recycling'))==12
assert len(results('S5-recycling'))==24
assert all(0<=float(x['p'])<=float(x['holm'])<=1 for x in results('S5-recycling'))
assert len(read('cpu'))==24
assert len(results('C-operations'))==1080
assert sum(x['timely_only']=='True' and x['joint']=='False' for x in results('C-decisions') if x['stack']=='php')==24
assert all(x['joint']==x['pooled'] for x in results('C-decisions'))
for x in results('F4'):
    assert float(x['low'])<=float(x['ratio'])<=float(x['high'])
    assert (float(x['ratio'])>1)==(x['metric']=='total_cpu_ms_per_success')
    assert (float(x['clean_median'])>1)==(x['metric']=='total_cpu_ms_per_success')
assert sum(x['client_review_required']=='True' for x in series('C') if x['stack']=='php')==133
for cutoff in [100,200,500]:
    for row in a:
        for op in ['ping','read','write']:
            if int(row[op+'_scheduled']):
                assert abs(int(float(row[op+'_timely_'+str(cutoff)]))/int(row[op+'_scheduled'])-float(row[op+'_attainment_'+str(cutoff)]))<1e-12
for row in read('main-936'):
    if row['stage']=='B':
        assert row['client_review_required']==row['client_cpu_pressure']
from recycling import signed_rank
assert signed_rank([0,0,0])==1 and signed_rank([2,2,-2,0])==1 and signed_rank([1,2,3])==.25
from aggregate import bootstrap_median
for item in results('resource-differences'):
    def block(stack):
        return sorted((u for u in a if u['stage']=='C' and u['stack']==stack and 'W'+str(['100/0','80/20','50/50','0/100'].index(item['mix'])+1) in u['cell'] and u['rate']==item['rate']),key=lambda u:int(u['rep']))
    x,y=block('go'),block('rust')
    metric=item['metric']
    values=[float(u[metric])-float(v[metric]) for u,v in zip(x,y,strict=True)]
    assert len(values)==12
    assert all(abs(l-float(item[k]))<1e-10 for k,l in zip(['lo','hi'],bootstrap_median(values)))
for number in range(1,6):
    display=rows(ref/('S'+str(number)+'-display.csv'))
    output=rows(outdir/('S'+str(number)+'.csv'))[1:]
    assert sorted(output)==sorted(display),('supporting',number)
    stats['S'+str(number)+'-printed']=len(display)
# Source matrix and capacities. The server's count and k6 scheduled denominator
# are distinct. Never estimate a denominator from a rounded RPS.
assert min(results('pilot-tuning'),key=lambda r:(-float(r['score']),float(r['p95']),int(r['workers'])))['workers']=='8'
assert all(float(x['client_peak_cpu_pct'])<340 for x in series('C'))
assert len([x for x in results('C-decisions') if x['review']=='True'])==136
assert len([x for x in read('extension') if float(x['client_peak_cpu_pct'])>=320 and not int(x['dropped_iterations'])])==2
assert max(float(x['client_peak_cpu_pct']) for x in read('extension'))<340
assert sum(float(x['client_peak_cpu_pct'])>=320 or int(x['dropped_iterations'])>0 for x in read('extension'))==12
for v in read('main-936'):
    if v['stage'] not in ['C','D']:continue
    for j in ['read','write']:
        if int(v[j+'_scheduled'])>0:
            assert int(v[j+'_scheduled'])==max(int(v[j+'_target_scheduled']),int(v[j+'_started'])+int(v[j+'_dropped']))
assert len(rows(outdir/'T3.csv'))==10
assert len(rows(outdir/'T6.csv'))==10
assert len(rows(outdir/'T9.csv'))==7
assert len(rows(outdir/'F4.csv'))==41
assert int(min(results('pilot-tuning'),key=lambda x:(-float(x['score']),float(x['p95']),int(x['workers'])))['workers'])==8
assert sum(int(u['dropped_iterations'])>0 for u in read('extension'))==10
assert len([x for x in results('S5-recycling') if x['metric']=='success_rps'])==4
assert len(read('main-936'))+len(read('cpu'))+len(read('recycling'))+len(read('double'))+len(read('extension'))==1488
operations=results('C-operations')
assert len({(x['cell'],x['stack'],x['rep'],x['operation']) for x in operations})==1080
assert len({(x['cell'],x['stack'],x['rep']) for x in read('main-936')})==936
assert len(results('pilot-tuning'))==4
assert all(int(v['n'])==24 for v in results('pilot-tuning'))
assert sum(x['stack']=='php' and x['rate']=='800' and x['cell'].startswith('C_W2') and x['slo_pass']=='True' for x in series('C'))==9
assert len(results('S4'))==10
assert len(results('S5'))==24
assert sum(int(x['drops']) for x in read('gate'))==0
# Read the checkout that contains this verifier, independently of the data location.
def check_checkout():
    checkout=Path(__file__).resolve().parents[2]
    study=json.loads((checkout / 'study-fingerprint.json').read_bytes())
    assert study['source_hash']==json.loads((data/'environment.json').read_text())['source_hash']
    h=hashlib.sha256()
    for f in study['files']:
        h.update(f.encode());h.update(bytes([0]));h.update((checkout / f).read_bytes())
    assert h.hexdigest()==study['source_hash']
    for plan,stage in [('main','main-936'),('extension','extension'),('double','double')]:
        scheduled=json.loads((checkout / 'plans' / (plan+'.json')).read_bytes())
        def design(r):return sorted((x['cell'],x['stack'],int(x['rep'])) for x in r)
        assert design(scheduled)==design(read(stage))
    def source(path):
        return (checkout / path).read_text()
    evidence = {
        'Read': [('db/init.sql','PRIMARY KEY'),('k6/benchmark.js','users.length === 20'),('k6/benchmark.js','users[0].created_at'),('scripts/bench.py','read contract failed')],
        'Write': [('k6/benchmark.js','response.status === 201'),('k6/benchmark.js','Number.isSafeInteger(response.json().id)'),('scripts/bench.py','verify-contract')],
        'Database': [('db/init.sql','NOT NULL UNIQUE'),('db/init.sql','DEFAULT CURRENT_TIMESTAMP')],
        'Execution': [('compose.yaml','PHP_WORKERS:-8'),('compose.yaml','PHP_MAX_REQUESTS:-500'),('compose.yaml','DB_CONNECTIONS:-32')]
    }
    display=rows(ref/'S7-display.csv')
    assert [r[0] for r in display]==list(evidence)
    for label,work,check_text in display:
        assert all(token in source(path) for path,token in evidence[label]),label
        assert work and check_text
        required = {'Read':('20','HTTP 200','first record'), 'Write':('JSON','HTTP 201','safe integer'), 'Database':('PostgreSQL','unique email','implicit transactions'), 'Execution':('eight','500','32')}
        assert all(word in work+' '+check_text for word in required[label]),label
    handlers = {
        'apps/php/routes/api.php': ['DB::selectOne', 'strlen($name) > 100', 'strlen($email) > 150', 'str_contains'],
        'apps/go/routes/api.go': ['db.SelectOne', 'len(input.Name) > 100', 'len(input.Email) > 150', 'strings.Contains'],
        'apps/rust/src/routes.rs': ['db::query!', 'input.name.len() > 100', 'input.email.len() > 150', "contains('@')"]
    }
    for path, tokens in handlers.items():
        code = source(path)
        assert all(token in code for token in tokens + ['INSERT INTO users', 'RETURNING id', 'ORDER BY id DESC']), path
    stats['S7-printed']=len(display)
    return display

s7_rows = check_checkout()

counts=[]
for r in sorted(series('C'),key=lambda x:int(x['rep'])):
    if r['stack']!='php' or r['cell']!='C_W2_read_heavy_800':continue
    row=[r['rep']]
    failed=[]
    for op in ('read','write'):
        n,i,v,h,d=[int(r[op+'_'+field]) for field in ('scheduled','started','successful','timely_200','dropped')]
        assert n>=i+d and i>=v>=h and h*100>=95*n
        if 100*(n-v)>n:failed.append(op)
        row.extend(map(str,[n,i,v,h,d]))
    assert (not failed)==(r['slo_pass']=='True')
    counts.append(row+['/'.join(failed) or '--'])
assert len(counts)==12 and counts==rows(ref/'S6-display.csv')
stats['S6-printed']=len(counts)
for number,content in [(6,counts),(7,s7_rows)]:
    with (outdir/f'S{number}.csv').open('w',newline='') as dest:
        writer=csv.writer(dest)
        writer.writerow(['run']+[op+'_'+field for op in ('read','write') for field in ('scheduled','started','successful','timely_200','dropped')]+['over_limit'] if number==6 else ['component','work','check'])
        writer.writerows(content)
report={'status':'PASS','run_counts':{'main':936,'post_hoc':96,'recycling':72,'cpu_new':24,'vu_doubled':360},'verified_rows':stats,'python':sys.version.split()[0]}
(outdir/'validation.json').write_text(json.dumps(report,indent=2)+'\n')
print('PASS:',len(stats),'independent file/display checks including PHP 24/24 contrasts, all F4 intervals and tables T3 to T9.')
