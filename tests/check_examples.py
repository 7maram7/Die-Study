"""Runs a study of the example coins and compares it with the true dies. Takes about a minute.
Run:  .venv/bin/python tests/check_examples.py"""
import csv,sys,tempfile
from itertools import combinations
from pathlib import Path
R=Path(__file__).resolve().parent.parent;sys.path.insert(0,str(R))
from diestudy import study
T={x['coin']:x for x in csv.DictReader((R/'examples/answers.csv').open())};bad=0
with tempfile.TemporaryDirectory() as out:
    r=study.run(str(R/'examples/Example coins'),out)
    print(len(r['coins']),'coins');bad+=len(r['coins'])!=len(T)
    for side,key in (('obv','obverse_die'),('rev','reverse_die')):
        d=r['sides'][side];c=[(T[r['coins'][i]['id']][key],l) for i,l in zip(d['coins'],d['labels'])]
        pairs=[(a[0]==b[0],a[1]==b[1]) for a,b in combinations(c,2)];both=sum(t and f for t,f in pairs);right=both/max(1,sum(f for _,f in pairs));found=both/sum(t for t,_ in pairs);ok=right>.9 and found>.7;bad+=not ok
        print(f"{'ok  ' if ok else 'FAIL'} {side}: {len(set(l for _,l in c))} dies found, {len(set(t for t,_ in c))} true; of the pairs put together {right:.0%} are right, of the true pairs {found:.0%} were found")
sys.exit(bool(bad))
