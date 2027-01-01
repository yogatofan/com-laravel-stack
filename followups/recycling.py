"""Run from the repository root on a disposable generator. See FOLLOWUPS.md."""
from pathlib import Path as P
import fcntl,sys,itertools,random
sys.path.insert(0,'scripts')
import bench as b

if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Enable protocol assertions')
    if sys.argv[1:] != ['--execute']:
        print('No load started. Review FOLLOWUPS.md and supply --execute on a prepared campaign only.')
        raise SystemExit(0)
    lock=P('results/.campaign.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    m=b.checked_manifest(P('results/cloud-study-001'),frozen=True)
    conf=m['config']
    assert conf['php_workers']==8 and conf['php_max_requests']==500 and conf['baseline_vus']==500 and conf['repetitions']==12 and conf['vu_budget_seconds']==0.15
    out=P('results/cloud-study-001-php-diagnostic').resolve()
    plan=[]
    for rep in range(1,13):
     for stage,w in [('B','ping'),('C','W3_balanced')]:
      c=next(x for x in b.cells_for(stage,conf) if x['workload']==w and (stage=='B' or x['rate']==1600))
      order=list(itertools.permutations([500,2000,10000]))
      random.Random(str(conf['random_seed'])+stage+str((rep-1)//6)).shuffle(order)
      for pos,limit in enumerate(order[(rep-1)%6],1):
       block=f"diag_{w}_{rep:02d}"
       plan.append(dict(c,stack='php',rep=rep,position=pos,block=block,run_id=f"{block}_{limit}_php",php_max_requests=limit))
    b.write_json(out/'plan.json',plan)
    b.write_json(out/'base-manifest.json',m)
    with b.quiesce(conf,out):
     b.control(conf,'start-db')
     for i,r in enumerate(plan,1):
      print(i,r['run_id'],flush=True)
      b.run_one(dict(conf,php_max_requests=r['php_max_requests']),out,r)
