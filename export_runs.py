"""Copy only approved run-level columns, never logs or credential files."""
from pathlib import Path
import csv,json,argparse,sys
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('session',type=Path)
    p.add_argument('destination',type=Path)
    p.add_argument('--schema',default='main-936',choices=['main-936','extension','cpu','double','recycling','pilot','generator','smoke'])
    opts=p.parse_args()
    cols=json.loads(Path('plans/export-schema.json').read_text())[opts.schema]
    chosen={}
    for f in sorted((opts.session/'runs').glob('*/*/attempt-*/status.json')):
        if json.loads(f.read_text())['state']!='complete':continue
        stage=f.parents[2].name
        if opts.schema=='main-936' and stage not in ['B','C','D']:continue
        if opts.schema=='pilot' and not stage.startswith('A-'):continue
        if opts.schema=='smoke' and stage!='A-smoke':continue
        data=json.loads((f.parent/'metrics.json').read_text())
        if opts.schema=='recycling':
            data['php_max_requests']=json.loads((f.parent/'run.json').read_text())['php_max_requests']
        chosen.setdefault(data['run_id'],{k:data.get(k) for k in cols})
    if not chosen:sys.exit("No complete measured runs")
    with opts.destination.open('x',newline='') as out:
        wr=csv.DictWriter(out,fieldnames=cols)
        wr.writeheader()
        wr.writerows(chosen[k] for k in sorted(chosen))
    print(len(chosen),'runs. Check completeness and session membership before publication.')
