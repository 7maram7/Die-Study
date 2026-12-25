import os,sys
if os.environ.get('DIESTUDY_SELFTEST'):            # build check: run a small study without the window
    from diestudy import study
    r=study.run(os.environ['DIESTUDY_SELFTEST'],os.environ['DIESTUDY_SELFTEST_OUT'])
    print('SELFTEST_OK',len(r['coins']),{s:len(set(d['labels'])) for s,d in r['sides'].items()},flush=True)
    from diestudy import align;align._net();print('LOFTR_OK',flush=True);sys.exit(0)
from diestudy.app import main
main()
