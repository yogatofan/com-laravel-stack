from pathlib import Path
import csv
from statistics import median
import os
root=Path(os.environ['SPE_DATA_ROOT']).resolve()
data=root/'data'
outdir=root/'derived'
outdir.mkdir(exist_ok=True)
def read(name):
    with (data/(name+'.csv')).open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))
def write(name,rows):
    with (outdir/(name+'.csv')).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
def med(g,key):
    return median(float(x[key]) for x in g)
def save_table(name,header,rows):
    write(name,[dict(zip(header,row,strict=True)) for row in rows])
