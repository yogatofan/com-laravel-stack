from common import read,outdir,data
import csv,pathlib,statistics as s,collections
P=pathlib.Path
a=read('main-936')
import matplotlib.pyplot as plt,numpy as np
from statistics import median as M
from pathlib import Path
out=outdir;out.mkdir(exist_ok=True)
plt.rcParams.update({'font.size':9,'svg.fonttype':'none','svg.hashsalt':'SPE-Laravel','axes.spines.top':False,'axes.spines.right':False,'axes.titleweight':'bold'})
def yes(x):return str(x)=='True'
def med(g,k):return M(float(x[k]) for x in g)
def write(n,rows):
 with (out/(n+'.csv')).open('w',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def save(i,f):
 for ax0 in f.axes:ax0.set_title('')
 if i==2:
  for ax0 in f.axes:
   for t in ax0.texts:t.set_color('white' if int(t.get_text().strip('*'))>=7 else 'black')
 if i==6:
  for ax0,lab in zip(f.axes,['Successful RPS','Read p95 (ms)','Dropped iterations']):ax0.set_ylabel(lab)
 if i==4:
  for ax0 in f.axes:
   for pt in ax0.lines:
    if pt.get_color()=='#b34121':pt.set_marker('D')
 if i==5:f.axes[1].ticklabel_format(axis='y',style='plain',useOffset=False)
 f.tight_layout(pad=1.3,w_pad=1.5,h_pad=.55)
 for j,ax0 in enumerate(f.axes[4:] if i==3 else f.axes):
  b=ax0.get_position()
  f.text((b.x0+b.x1)/2,-.015,'('+chr(97+j)+')',ha='center',va='top',weight='bold',fontsize=10)
 
 for ext in ['svg','pdf','png']:f.savefig(out/f'F{i}.{ext}',dpi=360,bbox_inches='tight')
 plt.close(f)
st=['php','go','rust'];colors=['#a63729','#116c91','#137354'];rates=[100,400,800,1600,3200];mix=['100/0','80/20','50/50','0/100']
def select(t,k,w='',r=0):
 return sorted([x for x in a if x['stage']==t and x['stack']==k and w in x['cell'] and (not r or int(x['rate'])==r)],key=lambda x:int(x['rep']))
def c(k,i,r):return select('C',k,'W'+str(i),r)
def flags(g):return sum(yes(x['client_review_required']) for x in g)
def passes(g):return sum(yes(x['slo_pass']) for x in g)
b=[]
for op in ['ping','read','write']:
 for k in st:
  g=select('B',k,op);b.append(dict(endpoint=op,stack=k,rps=med(g,'success_rps'),p95=med(g,op+'_success_p95_ms'),flags=flags(g)))
write('T3-runs',b)
f,ax=plt.subplots(1,3,figsize=(10,3.2),sharey=True)
grid=[]
for j,k in enumerate(st):
 z=np.array([[passes(c(k,i,r)) for r in rates] for i in range(1,5)])
 ax[j].imshow(z,cmap='Blues',vmin=0,vmax=14,aspect='auto')
 ax[j].set(xticks=range(5),xticklabels=rates,yticks=range(4),yticklabels=mix,title=k.upper(),xlabel='Offered RPS')
 for i,h in enumerate(z):
  for t,n in enumerate(h):
   g=c(k,i+1,rates[t]);q=flags(g)
   ax[j].text(t,i,str(n)+('*' if q else ''),ha='center',va='center',color='white' if n>=8 else 'black')
   grid.append(dict(stack=k,mix=mix[i],rate=rates[t],passes=n,flags=q,goodput=med(g,'goodput_200_rps'),drop_pct=M(100*float(x['dropped_iterations'])/float(x['scheduled']) for x in g)))
ax[0].set_ylabel('Read/write (%)');save(2,f);write('F2-F3',grid)
f,ax=plt.subplots(2,4,figsize=(8.2,4.6),sharex=True,sharey='row')
for i in range(4):
 ax[0,i].plot([0,3200],[0,3200],':',color='grey');ax[0,i].set_title(mix[i]+' read/write')
 for j,k in enumerate(st):
  v=[x for x in grid if x['stack']==k and x['mix']==mix[i]]
  for h,key in enumerate(['goodput','drop_pct']):ax[h,i].plot(rates,[x[key] for x in v],color=colors[j],marker='os^'[j],label=k.upper(),ms=6-j,fillstyle='none' if j==1 else 'full',ls=['-','--',':'][j])
 ax[1,i].set_xlabel('Offered RPS')
ax[0,0].set_ylabel('Goodput (RPS)');ax[1,0].set_ylabel('Dropped (%)');ax[0,0].legend(fontsize=10,loc='upper left',handlelength=1.4,borderpad=.25,labelspacing=.2)
for panel in f.axes:
 panel.tick_params(labelsize=10)
 panel.xaxis.label.set_size(10)
 panel.yaxis.label.set_size(10)
 panel.set_xticks([0,1600,3200])
save(3,f)
rng=np.random.default_rng(20261223)
def boot(v):
 v=np.array(v);return [float(x) for x in [np.median(v),*np.quantile(np.median(rng.choice(v,(5000,len(v))),axis=1),[.025,.975])]]
f,ax=plt.subplots(1,2,figsize=(8,6),sharey=True);rows=[]
for h,key in enumerate(['total_cpu_ms_per_success','app_memory_mean_mib']):
 for n,(i,r) in enumerate((i,r) for i in range(1,5) for r in rates):
  g=c('go',i,r);u=c('rust',i,r);assert passes(g)==passes(u)==12
  v=[float(x[key])/float(y[key]) for x,y in zip(g,u)];m,l,t=boot(v);q=flags(g)+flags(u)
  rows.append(dict(mix=mix[i-1],rate=r,metric=key,ratio=m,low=l,high=t,flags=q,clean_median=M(z for z,x,y in zip(v,g,u) if not yes(x['client_review_required']) and not yes(y['client_review_required']))))
  ax[h].plot([l,t],[n,n],color='#305877');ax[h].plot(m,n,'o',color='#b34121' if q else '#136f75',ms=4)
 ax[h].axvline(1,color='gray',ls=':');ax[h].set_title(['CPU time per success','Application memory'][h]);ax[h].set_xlabel('Go / Rust');ax[h].set_yticks(range(20),[f"{r['mix']}   {r['rate']}" for r in rows[:20]])
ax[0].invert_yaxis();ax[0].set_ylabel('Read/write (%)  ·  RPS');save(4,f);write('F4',rows)

f,ax=plt.subplots(1,2,figsize=(8,3.3));d=[]
for j,k in enumerate(st):
 for h,key in enumerate(['read_success_p95_ms','read_success_rps']):
  vals=[]
  for w in [0,125,500]:
   g=select('D',k,'_w'+str(w));assert len(g)==12
   vals.append(med(g,key));ax[h].scatter([w+(j-1)*6]*12,[float(x[key]) for x in g],color=colors[j],alpha=.22,s=12)
   d.append(dict(stack=k,write=w,metric=key,median=vals[-1],flags=flags(g)))
  ax[h].plot([0,125,500],vals,marker='os^'[j],color=colors[j],label=k.upper(),ls=['-','--',':'][j]);ax[h].set(xticks=[0,125,500],xlabel='Added writes/s')
ax[0].set(yscale='log',ylabel='Read p95 (ms)');ax[1].set_ylabel('Successful reads/s');ax[0].legend(fontsize=7);save(5,f);write('F5',d)
groups=[[x for x in read('cpu') if x['cell'].startswith('D_php_cpu'+str(i))] for i in [1,2]]
groups.append(select('D','php','w500'))
f,ax=plt.subplots(1,3,figsize=(10,3.5))
for h,key in enumerate(['success_rps','read_success_p95_ms','dropped_iterations']):
 for g in groups:g.sort(key=lambda x:int(x['rep']))
 vals=[[float(x[key]) for x in g] for g in groups]
 for x,y in zip(*vals[:2]):ax[h].plot([0,1],[x,y],color='#63869c',alpha=.55,marker='o',ms=3)
 ax[h].scatter(np.linspace(1.92,2.08,12),vals[2],marker='D',color='#ba552f',s=12)
 ax[h].set(xticks=[0,1,2],xticklabels=['1 CPU\n300 VU','2 CPU\n300 VU','2 CPU\n150 VU*'],title=['Successful RPS','Read p95 (ms)','Dropped iterations'][h])
save(6,f)

import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
from pathlib import Path
plt.rcParams['svg.fonttype']='none'
f,ax=plt.subplots(figsize=(10,3.65))
ax.set(xlim=(0,100),ylim=(0,37))
ax.axis('off')
def box(x,y,w,h,label,bg='#eaf3f8',edge='#386585',fs=11):
 ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle='round,pad=0.08,rounding_size=.8',fc=bg,ec=edge,lw=1.15))
 ax.text(x+w/2,y+h/2,label,ha='center',va='center',color='#142f45',fontsize=fs,linespacing=1.38)
def arrow(x,y,u,v):
 ax.annotate('',xy=(u,v),xytext=(x,y),arrowprops=dict(arrowstyle='-|>',lw=1.3,mutation_scale=12,color='#40596c'))
for x,w,t in [(1,27,'Generator VM'),(44,55,'Target VM')]:
 box(x,20,w,16,'','#f7fafc','#899fae')
 ax.text(x+w/2,33,t,ha='center',va='center',weight='bold',fontsize=11,color='#142f45')
box(3,22,23,8,'k6 + controller')
box(46,22,23,8,'PHP, Go or Rust','#e1f3ed','#267664')
box(78,22,19,8,'PostgreSQL')
for x,u,t in [(28,44,'HTTP'),(69,78,'SQL')]:
 arrow(x,26,u,26)
 ax.text((x+u)/2,27.6,t,ha='center',fontsize=9)
ax.text(50,17.2,'(a)',weight='bold',ha='center')
for i,(x,w,t) in enumerate([(1,20,'A   Calibration'),(26,19,'B   500 VUs'),(50,20,'C   Rate × mix'),(75,24,'D   Fixed reads')]):
 box(x,5,w,8,t,*([('#eef2f6','#788c9e'),('#e1f3ed','#267664')][int(i>0)]),fs=10)
 if i:arrow(x-5,9,x,9)
ax.text(50,1.7,'(b)',weight='bold',ha='center')
for ext in ['png','svg','pdf']:f.savefig(out/'F1.{}'.format(ext),dpi=360,bbox_inches='tight',pad_inches=.06)
