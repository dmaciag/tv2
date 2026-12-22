from detect import *
data=pd.read_csv('example.csv',parse_dates=['bar_label'],index_col='bar_label')
for name,date,confirm in [('SNDK / RKLB    8H session','2025-07-11','2025-07-14'),('TTD / √(GTLB × DUOL)    1W','2026-07-27','2026-08-03')]:
    t=data[data.series==name].copy()
    def find(t):
        p=pivots(t)
        return next(d for d in scan(t,p[4],p[5],5)[0] if d['selected'])
    d=find(t)
    assert str(d['attempt'].date())==date and str(d['confirmation'].date())==confirm
    assert d['turn']=='stall' and d['sharp']
    t[['macd','signal']]*=100
    assert compare(d,find(t))<1e-10
s=data[data.series=='SNDK / RKLB    8H session'].copy()
p=pivots(s)
assert scan(s,p[0],p[1],1)[1]=='INSUFFICIENT'
s.signal=s.macd-1
assert not scan(s,p[4],p[5],5)[0]
print('Both markers, scale invariance, insufficient coverage and crossover exclusion passed.')
