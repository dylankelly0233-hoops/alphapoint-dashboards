"""cuts_stress.py (research, 2026-12-21): attempts to break the four passes of cuts_research.py, run after the results, plus the retest of the CFB Power 4 totals rule on the new total. Run: CUTS_DATA=<folder with research_cache> python cuts_stress.py"""
import sys,os; R=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,R); os.chdir(os.environ['CUTS_DATA'])
import numpy as np,pandas as pd,cuts_research as c
from concurrent.futures import ProcessPoolExecutor
def r(v): v=np.asarray(v,float); v=v[~np.isnan(v)]; return f'{v.mean():.3f}/{len(v)}' if len(v) else '-'
def nfl():
    o=[]; P=lambda *a:o.append(' '.join(map(str,a)))
    g=pd.read_csv('https://github.com/nflverse/nfldata/raw/master/data/games.csv',low_memory=False); g=g[g.season>=2009]
    g['date']=pd.to_datetime(g.gameday); last={}
    L=pd.concat([g[['game_id','date','home_team','weekday']].set_axis(['gid','date','t','wd'],axis=1),g[['game_id','date','away_team','weekday']].set_axis(['gid','date','t','wd'],axis=1)]).sort_values(['t','date'])
    L['mon']=L.groupby('t').wd.shift().eq('Monday'); mon=set(L[L.mon].gid); reg=set(g[g.game_type=='REG'].game_id)
    d=pd.read_csv('research_cache/nfl_totals_preds.csv').rename(columns={'total_line':'close','game_id':'gid'})
    def bets(d,new,b,gap): x=d[new]-d[b]; w=c.won(d.y,d[b]); return c.only(np.where(x>0,w,1-w),x.abs()>=gap)
    P('== NFL TOTALS (opener)'); 
    for v in ('current','stats','weather','chk_nowx'): P(v,{k:(r(bets(d,v,'open',k)),'close',r(bets(d,v,'close',k))) for k in (2,2.5,3,3.5,4,5)})
    b=bets(d,'stats','open',3); m=d.gid.isin(mon)
    P('teams off Monday',r(b[m]),'| neither off Monday',r(b[~m]),'| regular season',r(b[d.gid.isin(reg)]),'playoffs',r(b[~d.gid.isin(reg)]))
    P('by season',{s:r(b[d.season==s]) for s in sorted(d.season.unique())})
    s=np.sign(d.stats-d.open)*(d.close-d.open); k=(d.stats-d.open).abs()>=3; P('line moves our way',round((s[k]>0).mean(),3),'against',round((s[k]<0).mean(),3),'avg pts',round(s[k].mean(),2))
    x=(d.stats-d.open); P('opener bias',round((d.y-d.open).mean(),2),'over rate all',r(c.won(d.y,d.open)))
    for hook in (0.5,1): 
        q=np.sign(x)*(d.y-d.open)-hook; P('if we got a number',hook,'worse',r(np.where((x.abs()>=3)&(q!=0),(q>0)*1.,np.nan)))
    # spread + success rate
    p=pd.read_csv('research_cache/nflm_v2_preds.csv').rename(columns={'game_id':'gid'}); p=p[~p.post.astype(bool)]
    t=pd.read_csv('research_cache/nflm_team_games.csv'); t=t[t.season_type=='REG'].rename(columns={'game_id':'gid','week':'t'})
    F=c.form(t[['season','gid','t','team','opp','sr','epa']],['sr','epa'],3); fix={'OAK':'LV','SD':'LAC','STL':'LA'}; F['team']=F.team.replace(fix)
    G=g[['game_id','home_team','away_team']].set_axis(['gid','home','away'],axis=1).replace({'home':fix,'away':fix}); X=c.join(G,F)
    p=p.merge(X.assign(lean=X.h_o_sr-X.a_o_sr,lepa=X.h_o_epa-X.a_o_epa,lde=X.a_d_sr-X.h_d_sr)[['gid','lean','lepa','lde']],on='gid')
    P('== NFL SPREADS',len(p))
    for bn in ('open','close'):
        x=p.v2-p[bn]; w=c.won(p.margin,p[bn]); v=np.where(x>0,w,1-w); L=np.where(p.lean>0,w,1-w); ag=np.sign(p.lean)==np.sign(x)
        P(bn,'model alone',{k:r(v[x.abs()>=k]) for k in (1,1.5,2,2.5,3,4)}); P(bn,'agrees',{k:r(v[(x.abs()>=k)&ag]) for k in (1,1.5,2,2.5,3,4)}); P(bn,'disagrees (model side)',{k:r(v[(x.abs()>=k)&~ag]) for k in (1.5,2,2.5,3)})
        P(bn,'Moving the Chains alone, same games',r(L),'| when model is within 2',r(L[x.abs()<2]),'| EPA agrees',r(v[(x.abs()>=2)&(np.sign(p.lepa)==np.sign(x))]),'defense SR agrees',r(v[(x.abs()>=2)&(np.sign(p.lde)==np.sign(x))]))
        k=(x.abs()>=2)&ag; P(bn,'by season',{s:r(v[k&(p.season==s)]) for s in sorted(p.season.unique())}); P(bn,'off Monday',r(v[k&p.gid.isin(mon)]),'not',r(v[k&~p.gid.isin(mon)]))
        if bn=='open': 
            s=np.sign(x)*(p.close-p.open); P('line moves our way',round((s[k]>0).mean(),3),'against',round((s[k]<0).mean(),3),'avg',round(s[k].mean(),2))
            for h in (.5,1): q=np.sign(x)*(p.margin-p.open)-h; P('a number',h,'worse',r(np.where(k&(q!=0),(q>0)*1.,np.nan)))
    return '\n'.join(o)
def nba():
    import pro_systems_research as pr
    o=[]; P=lambda *a:o.append(' '.join(map(str,a))); g=pr.load('nba'); parts=[]
    for me,op in (('h','a'),('a','h')): parts.append(pd.DataFrame({'season':g.season,'gid':g.gid,'t':g.start,'team':g['home' if me=='h' else 'away'],'opp':g['away' if me=='h' else 'home'],'m':g[me+'_fg3m'],'a':g[me+'_fg3a'],'p3':g[me+'_fg3m']/g[me+'_fg3a'],'pts':g['hs' if me=='h' else 'as']}))
    L=pd.concat(parts,ignore_index=True); X=c.join(g,c.form(L,['p3','pts'],10)); y=X.hs+X['as']; w=c.won(y,X.total); early=X.start<pr.SPLIT
    e=X.h_o_p3+X.a_o_p3+X.h_d_p3+X.a_d_p3; has=~np.isnan(w); cut=np.nanquantile(e[early&has],.25)
    P('== NBA low 3P% -> over; cut',round(cut/4,4)); k=e<=cut
    P('by season over rate: flagged | all games',{s:(r(w[k&(X.season==s)]),r(w[X.season==s])) for s in sorted(X.season.unique())})
    P('cut position',{q:r(w[e<=np.nanquantile(e[early&has],q)]) for q in (.1,.15,.2,.25,.3,.4,.5)},'high quarter',r(w[e>=np.nanquantile(e[early&has],.75)]))
    rk=e.where(has).groupby(X.season).rank(pct=True); P('lowest quarter within each season',r(w[rk<=.25]),{s:r(w[(rk<=.25)&(X.season==s)]) for s in sorted(X.season.unique())})
    own=X.h_o_p3+X.a_o_p3; al=X.h_d_p3+X.a_d_p3; P('own shooting only',r(w[own<=np.nanquantile(own[early&has],.25)]),'opponents shooting only',r(w[al<=np.nanquantile(al[early&has],.25)]))
    n=X.groupby('season').cumcount(); f=n/X.groupby('season').gid.transform('size'); P('part of season',{nm:(r(w[k&m]),r(w[m])) for nm,m in {'first third':f<1/3,'middle':(f>=1/3)&(f<2/3),'last':f>=2/3}.items()})
    pts=X.h_o_pts+X.a_o_pts+X.h_d_pts+X.a_d_pts; P('gap: total vs both teams season scoring', round((X.total-pts/2)[k&has].mean(),2), round((X.total-pts/2)[~k&has].mean(),2)); P('avg result minus total flagged',round((y-X.total)[k&has].mean(),2),'others',round((y-X.total)[~k&has].mean(),2))
    P('return at posted over price',round(np.nanmean(c.pay(w,X.over_odds)[k]),4),np.isfinite(c.pay(w,X.over_odds)[k]).sum())
    D=L.sort_values('t'); by=D.groupby(['team','season']); D['m5']=by.m.transform(lambda s:s.shift().rolling(5).sum()); D['a5']=by.a.transform(lambda s:s.shift().rolling(5).sum()); D=D.set_index(['gid','team'])
    last=lambda t:np.array([D.m5.get((i,j),np.nan)/D.a5.get((i,j),np.nan) for i,j in zip(X.gid,X[t])]); cs=(last('home')<=.3417)&(last('away')<=.3417)
    P('Cold Snap Over (tracked) all',r(w[cs]),'overlap',r(w[cs&k]),'new flag without it',r(w[k&~cs]))
    return '\n'.join(o)
def cbb():
    import cbb_model_v2 as v
    o=[]; P=lambda *a:o.append(' '.join(map(str,a))); bs=[]
    for s in (2025,2026,2027):
        b=v.derive(pd.read_csv(f'research_cache/cbbv_box2_{s}.csv'),set(pd.read_csv(f'research_cache/cbb_teams_{s}.csv')['team'])); bs.append(b.assign(season=s,gid=b.game_id,t=b.date,opp=b.opponent)[['season','gid','t','team','opp','p3']])
    L=pd.concat(bs,ignore_index=True); T=pd.concat([pd.read_csv(f'research_cache/cbb_totals_{s}.csv') for s in (2025,2026,2027)]).drop_duplicates(['date','home','away'])
    ids=L[['t','team','opp','gid']].set_axis(['date','home','away','gid'],axis=1); ids['date']=ids.date.astype(str).str[:10]; X=c.join(T.merge(ids,on=['date','home','away']),c.form(L,['p3'],10)); y=X.hp+X.ap
    e=X.h_o_p3+X.a_o_p3+X.h_d_p3+X.a_d_p3; P('== CBB 3P% and totals, lowest / highest quarter by season')
    for b in ('open','close'):
        w=c.won(y,X[b]); h=pd.Series(~np.isnan(w)); rk=e.where(h).groupby(X.season).rank(pct=True); P(b,'low->over',r(w[rk<=.25]),'high->under',r(1-w[rk>=.75]),'all over',r(w),{s:(r(w[(rk<=.25)&(X.season==s)]),r(1-w[(rk>=.75)&(X.season==s)])) for s in (2025,2026,2027)})
    return '\n'.join(o)
def cfb():
    import cfb_totals_test as ct
    o=[]; P=lambda *a:o.append(' '.join(map(str,a))); gs,ts=[],[]
    for yr in range(2016,2027):
        g,a=ct.load(yr); gs.append(g); a=a[a.game_id.isin(g.id)].merge(g[['id','date']],left_on='game_id',right_on='id'); ts.append(a.assign(season=yr,gid=a.game_id,t=a.date,opp=a.opponent)[['season','gid','t','team','opp','plays']])
    G=pd.concat(gs,ignore_index=True).rename(columns={'id':'gid','homeTeam':'home','awayTeam':'away'}); X=c.join(G[['gid','season','date','home','away','homePoints','awayPoints','open','close']],c.form(pd.concat(ts,ignore_index=True),['plays'],3)); y=X.homePoints+X.awayPoints
    e=X.h_o_plays+X.a_o_plays+X.h_d_plays+X.a_d_plays; P('== CFB fast teams -> under')
    for b in ('open','close'):
        w=1-c.won(y,X[b]); h=pd.Series(~np.isnan(w)); q=e[h&(X.season<=2020 if b=='close' else X.season<=2022)].quantile(.75); k=e>=q; rk=e.where(h).groupby(X.season).rank(pct=True)
        P(b,'fixed cut',round(q/4,1),r(w[k]),'| top quarter within season',r(w[rk>=.75]),'by season',{s:(r(w[k&(X.season==s)]),r(w[(rk>=.75)&(X.season==s)])) for s in sorted(X.season.unique())},'all under',r(w))
    # the promised retest: Power 4 rule on the new total, same engine as Best spots
    import segment_test as st
    d=pd.read_csv('research_cache/cfb_totals_preds.csv').rename(columns={'homeTeam':'home','awayTeam':'away'}).dropna(subset=['open','close']); d['date']=pd.to_datetime(d.date)
    P('== P4 totals rule, Best Spots engine')
    for v in ('current','level'):
        w=d.rename(columns={v:'ours'}); w=w[['date','season','home','away','open','close','ours','y']].copy(); w=st.features(st._college(w,'cfb'),'total','cfb').sort_values('date'); mo=w.date.dt.to_period('M'); sig={}
        for m in mo.unique():
            q=w[mo<m]
            if len(q)>=st.MIN_PRIOR: sig[m]=float((q.y-q.close).std())
        cut=w.date.quantile(.6)
        for nm,gg in (('P4',w[w.p4==1]),('all',w)):
            z=st.run_segment(gg,'cfb','total',sig); zc=st.run_segment(gg,'cfb','total',sig,at='close'); P(v,nm,'all',st._rate(z),'first',st._rate(z[z.date<cut])['rate'],'second',st._rate(z[z.date>=cut])['rate'],'close',st._rate(zc)['rate'],{s_:r(z.won[z.season==s_]) for s_ in sorted(z.season.unique())})
    return '\n'.join(o)
def job(k): return globals()[k]()
if __name__=='__main__':
    with ProcessPoolExecutor(4) as ex:
        for s in ex.map(job,['nfl','nba','cbb','cfb']): print(s,'\n')
