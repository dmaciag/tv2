"""Run python detect.py [example.csv]. Requires numpy, pandas, scipy.
Input columns: series, bar_label, macd, signal. Supply one frozen window per series.
Compare all pairs except the reserved appendix named Weekly full history.
"""
import sys
import numpy as np
import pandas as pd
from scipy.signal import find_peaks
from scipy.ndimage import gaussian_filter1d
from pathlib import Path

def pivots(t):
    v=t.macd.dropna()
    if len(v)<6 or t.macd.iloc[-len(v):].isna().any(): raise ValueError('Insufficient or discontinuous MACD')
    y=v.to_numpy()
    z=gaussian_filter1d(y,max(1,len(y)*.01),mode='nearest')
    peaks=lambda sign: find_peaks(sign*z,prominence=.06*np.ptp(z))[0]
    lows=peaks(-1)
    if not len(lows): raise ValueError('No trough')
    a=lows[0]
    turns=sorted(i for i in [*lows,*peaks(1)] if i>=a)
    if len(turns) not in (4,5): raise ValueError('Different turn count')
    q=[np.argmax(y[:a])]+turns[:4]+[turns[4] if len(turns)>4 else len(y)-1]
    r=[q[0]]
    for j in range(1,6):
        left=(q[j-1]+q[j])//2+1
        right=(q[j]+q[j+1])//2+1 if j<5 else len(y)
        r.append(left+np.argmax((-1)**j*y[left:right]))
    if list(np.sign(np.diff(y[r])))!=[-1,1,-1,1,-1]: raise ValueError('Wrong swing order')
    return np.array(r)+len(t)-len(v)

def scan(t,a,b,j):
    m=t.macd.to_numpy()
    g=m-t.signal.to_numpy()
    n=b-a
    scale=np.ptp(m[a:b+1])
    goal={1:.50,5:.70}[j]
    found=[]
    if n<3 or not (scale>0): return [],'INSUFFICIENT'
    coverage=True
    for i in range(a+1,b):
        u=(i-a)/n
        if not .35<=u<=.85: continue
        if not np.isfinite(g[i-1:i+2]).all():
            coverage=False
            continue
        if not (g[i-1]<g[i]<0 and g[i+1]<g[i] and m[i+1]<m[i]):continue
        h=i-1
        while h>a and g[h-1]<g[h]:h-=1
        if h>a and not np.isfinite(g[h-1]):
            coverage=False
            continue
        C=(g[i]-g[h])/abs(g[h])
        if C<.15:continue
        L=np.max(m[h:i+1]-np.minimum.accumulate(m[h:i+1]))/scale
        before=(m[i]-m[h])/(i-h)
        after=m[i+1]-m[i]
        B=(before-after)*n/scale
        R=(g[i]-g[i+1])/abs(g[h])
        d=dict(series=t.series.iloc[0],swing=j,start=t.index[h],attempt=t.index[i],
               confirmation=t.index[i+1],U=u,C=C,L=L,B=B,R=R,
               turn='rise' if L>=.01 else 'stall',sharp=B>=.5 and R>=.10,
               provisional=(a==t.macd.notna().to_numpy().argmax() or b==len(t)-1),
               selected=False)
        found.append(d)
    eligible=found
    if eligible:
        min(eligible,key=lambda d:abs(d['U']-goal))['selected']=True
        return found,'DETECTED'
    return found,'ABSENT' if coverage else 'INSUFFICIENT'

def compare(x,y):
    dif=[abs(x['U']-y['U']),abs(x['C']-y['C']),abs(x['L']-y['L'])]
    for f in ['B','R']:
        dif.append(abs(x[f]/(1+abs(x[f]))-y[f]/(1+abs(y[f]))))
    return np.sqrt(np.mean(np.square(dif)))

def run(file):
    data=pd.read_csv(file,parse_dates=['bar_label'],index_col='bar_label')
    rows=[]; states=[]; pairs=[]
    for name,t in data.groupby('series',sort=False):
        if name=='Weekly full history':continue
        if t.index.has_duplicates or not t.index.is_monotonic_increasing:raise ValueError('Check dates')
        try:p=pivots(t)
        except ValueError as err:
            states.append((name,0,str(err)))
            continue
        for j in [1,5]:
            events,state=scan(t,p[j-1],p[j],j)
            rows.extend(events);states.append((name,j,state))
    from itertools import combinations
    for x,y in combinations([r for r in rows if r['selected']],2):
        if x['swing']==y['swing']:
            pairs.append((x['series'],y['series'],x['swing'],compare(x,y)))
    pd.DataFrame(rows).to_csv('attempts.csv',index=False)
    pd.DataFrame(states,columns=['series','swing','state']).to_csv('coverage.csv',index=False)
    pd.DataFrame(pairs,columns=['left','right','swing','distance']).to_csv('distances.csv',index=False)
if __name__=='__main__':run(Path(sys.argv[1] if len(sys.argv)>1 else 'example.csv'))
