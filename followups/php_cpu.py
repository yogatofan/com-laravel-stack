"""Run from the repository root on a disposable generator. See FOLLOWUPS.md."""
import fcntl
import json
import random
import statistics as stats
import sys
from pathlib import Path

sys.path.insert(0, 'scripts')
import bench as b


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Enable protocol assertions')
    if sys.argv[1:] != ['--execute']:
        print('No load started. Review FOLLOWUPS.md and supply --execute on a prepared campaign only.')
        raise SystemExit(0)
    study = Path('results/cloud-study-001')
    out = study.parent / 'cloud-study-001-d-php-cpu'
    with (study.parent / '.campaign.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        m = b.checked_manifest(study, frozen=True)
        c = dict(m['config'])
        assert (c['app_cpus'], c['db_cpus'], c['php_workers'], c['php_max_requests'], c['repetitions']) == (2, 2, 8, 500, 12)
        extension = json.loads((study / 'extension-D.json').read_text())
        assert extension['read_rps'] == 500 and 500 in extension['write_rps']
        c['vu_budget_seconds'] = 0.30
        assert c['max_vus_total'] >= 300 and c['min_vus_per_endpoint'] <= 150
        b.write_json(out/'configuration.json', dict(m, config=c, comparison=dict(read_rps=500, write_rps=500, read_vus=150, write_vus=150)))
        order = [1] * 6 + [2] * 6
        random.Random(c['random_seed']).shuffle(order)
        runs = []
        for rep, first in enumerate(order, 1):
            for position, cpus in enumerate([first, 3-first], 1):
                cell = b.cell(f'D_php_cpu{cpus}', 'D', 'fixed_read', rate=1000, read=500, write=500, cpus=cpus, workers=8, stack='php')
                runs.append(dict(cell, stack='php', rep=rep, position=position, block=f'php_cpu_rep{rep:02d}', run_id=f'D_php_cpu{cpus}_rep{rep:02d}_php'))
        b.write_json(out/'plan.json', runs)
        with b.quiesce(c,out):
            b.control(c,'start-db')
            for i,r in enumerate(runs,1):
                if not b.completed(out,r):
                    print(f'run {i}/24 {r["run_id"]}',flush=True)
                    b.run_one(c,out,r)
                attempt = next(p for p in (out/'runs/D'/r['run_id']).glob('attempt-*') if json.loads((p/'status.json').read_text())['state']=='complete')
                summary=json.loads((attempt/'measure-k6.json').read_text())
                assert summary['metrics']['vus_max']['values']['max']==300
                print(f'verified {i}/24',flush=True)

    def collect(path, prefix):
        result={}
        for p in (path/'runs/D').glob(prefix+'/attempt-*/metrics.json'):
            if json.loads(p.with_name('status.json').read_text())['state'] != 'complete':
                continue
            row=json.loads(p.read_text())
            assert row['rep'] not in result
            result[row['rep']]=row
        assert set(result)==set(range(1,13))
        return result

    groups = {
        'original_2cpu_150vu':collect(study,'D_r500_w500_rep*_php'),
        '1cpu_300vu':collect(out,'D_php_cpu1_rep*_php'),
        '2cpu_300vu':collect(out,'D_php_cpu2_rep*_php'),
    }
    rng=random.Random(2412)
    fields=['success_rps','read_success_rps','write_success_rps','read_success_p95_ms','read_success_p99_ms','write_success_p95_ms','app_cpu_mean_cores','db_cpu_mean_cores','client_peak_cpu_pct','dropped_iterations']
    result={'groups':{},'paired':{}}
    for tag, rows in groups.items():
        a=list(rows.values())
        result['groups'][tag]={**{k:stats.median(r[k] for r in a) for k in fields},'slo_pass':sum(r['slo_pass'] for r in a),'k6_pressure':sum(r['client_cpu_pressure'] or r['client_memory_pressure'] for r in a),'drop_pct':100*sum(r['dropped_iterations'] for r in a)/sum(r['scheduled'] for r in a)}
    for label,x,y in [('cpu','1cpu_300vu','2cpu_300vu'),('vu','original_2cpu_150vu','2cpu_300vu')]:
        report={}
        for k in fields:
            diffs=[groups[y][i][k]-groups[x][i][k] for i in range(1,13)]
            sims=sorted(stats.median(rng.choices(diffs,k=12)) for _ in range(10000))
            report[k]={'median_delta':stats.median(diffs),'ci95':[sims[249],sims[9749]]}
        result['paired'][label]=report
    b.write_json(out/'analysis.json',result)
    print(json.dumps(result),flush=True)
