"""Reconstructed runner for two supplementary sessions; dry-run by default."""
import argparse
import fcntl
import sys
from pathlib import Path
sys.path.insert(0,'scripts')
import bench as b

def campaign(name,execute):
    base=Path('results/cloud-study-001')
    key='double' if name=='vu2' else 'extension'
    plan=b.read_json(Path('plans')/(key+'.json'))
    assert len(plan)==(360 if name=='vu2' else 96)
    if not execute:
        print(name, len(plan), 'formal runs', 'plus 8 calibration checks' if name=='ext' else '')
        return
    if not __debug__:raise RuntimeError('Never disable protocol assertions')
    with (base.parent/'.campaign.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        m=b.checked_manifest(base,frozen=True)
        c=dict(m['config'])
        assert c['php_workers']==8 and c['repetitions']==12 and c['vu_budget_seconds']==.15
        if name=='vu2':
            c['vu_budget_seconds']=.30
            assert c['max_vus_total']>=960
        out=base.parent/('cloud-study-001-'+name)
        out.mkdir(exist_ok=False)
        b.write_json(out/'manifest.json',dict(m,config=c))
        b.write_json(out/'plan.json',plan)
        with b.quiesce(c,out):
            b.control(c,'start-db')
            if name=='ext':
                (out/'calibration').mkdir()
                cal=dict(c,warmup_seconds=15,measurement_seconds=30)
                for u in b.read_json(Path('plans/gate.json')):
                    x=b.run_one(cal,out/'calibration',u)
                    if (x['client_peak_cpu_pct'] is None or x['client_peak_cpu_pct']>=320
                        or x['client_memory_pressure'] or x['dropped_iterations'] or x['started']<.99*144000):
                        raise SystemExit('Stopped at the calibration gate')
            folder=out/'formal' if name=='ext' else out
            folder.mkdir(exist_ok=True)
            for u in plan:
                b.run_one(c,folder,u)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['vu2','ext'])
    parser.add_argument('--execute',action='store_true',help='Start real network load on the dedicated test pair')
    v=parser.parse_args()
    campaign(v.mode,v.execute)
