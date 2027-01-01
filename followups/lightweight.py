"""Run from the repository root on a disposable generator. See FOLLOWUPS.md."""
import sys,os,fcntl,shutil,subprocess
from pathlib import Path
sys.path.insert(0,'scripts')
import bench as b

if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Enable protocol assertions')
    if sys.argv[1:] != ['--execute']:
        print('No load started. Review FOLLOWUPS.md and supply --execute on a prepared campaign only.')
        raise SystemExit(0)
    lock=Path('results/.campaign.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    m=b.checked_manifest(Path('results/cloud-study-001'),frozen=True)
    c=m['config']
    assert c['baseline_vus']==500 and c['php_max_requests']==500 and c['repetitions']==12 and os.cpu_count()==4
    out=Path('results/B-light-001').resolve()
    p=out/'benchmark-light.js'
    js=Path('k6/benchmark.js').read_text()
    js=js[:js.index('const latencyThresholds')] + js[js.index('if (!base'):]
    js=js[:js.index('const metrics =')] + """const invalid = new Counter(closedOp + '_invalid');
    const timely = new Counter(closedOp + '_timely_200');
    """ + js[js.index('const startTime'):]
    js=js[:js.index('  thresholds:')]+"  systemTags: ['scenario'],\n"+js[js.index('  discardResponseBodies:'):];js=js[:js.index('  systemTags: [\'status')] +js[js.index('};\n\nconst params'):]
    js=js.replace('  const m = metrics[op];\n  m.started.add(1);','')
    js=js[:js.index('  m.completed.add')] + """  if (!valid) invalid.add(1);
      else if (ms <= 200) timely.add(1);
    }

    """ + js[js.index('export function ping'):]
    js=js.replace('  return {\n    [summaryPath]',"""  const m = data.metrics;
      const count = m.http_reqs.values.count;
      const errors = m[closedOp + '_invalid']?.values.count || 0;
      if (mode !== 'closed' || count !== m.iterations.values.count || !count) throw Error('Incomplete iterations');
      const counter = n => ({type:'counter',values:{count:n}});
      m[closedOp+'_started']=counter(count);
      m[closedOp+'_completed']=counter(count);
      m[closedOp+'_successful']=counter(count-errors);
      m[closedOp+'_latency_all_ms']=m.http_req_duration;
      if (!errors) m[closedOp+'_latency_success_ms']=m.http_req_duration;
      return {
        [summaryPath]""")
    assert js==Path('plans/check-lite.js').read_text()
    p.write_text(js)
    import hashlib
    m['light_sha256']=hashlib.sha256(p.read_bytes()).hexdigest()
    b.write_json(out/'manifest.json',m)
    orig=subprocess.Popen
    def launch(cmd,*args,**kwargs):
     if isinstance(cmd,list) and cmd[:2]==['k6','run']:
      assert cmd[-1].endswith('/k6/benchmark.js')
      cmd=[*cmd[:-1],str(p)]
     return orig(cmd,*args,**kwargs)
    subprocess.Popen=launch
    plan=b.matrix('B',c)
    assert len(plan)==108
    b.write_json(out/'plan.json',plan)
    with b.quiesce(c,out):
     b.control(c,'start-db')
     for phase in ['check','formal']:
      session=out/phase
      session.mkdir(exist_ok=True)
      runs=[r for r in plan if r['rep']<=3 and (r['stack']=='rust' or (r['stack']=='go' and r['closed_op']=='ping'))] if phase=='check' else plan
      conf=dict(c,warmup_seconds=15,measurement_seconds=25,idle_seconds=2,cooldown_seconds=2) if phase=='check' else c
      assert len(runs)==(12 if phase=='check' else 108)
      for i,r in enumerate(runs,1):
       print(phase,i,r['run_id'],flush=True)
       row=b.run_one(conf,session,r)
       print('CPU',row['client_peak_cpu_pct']/4,flush=True)
       if phase=='check' and (row['client_peak_cpu_pct']>320 or row['client_memory_pressure'] or row['successful']!=row['http_requests'] or not row['successful']):
        (out/'unsafe').touch()
      if (out/'unsafe').exists():sys.exit(2)
