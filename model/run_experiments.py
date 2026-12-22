# -*- coding: utf-8 -*-
"""Вычислительный эксперимент: 20 сценариев × 30 прогонов (начальные числа 31400–31429).
Запуск:  python run_experiments.py   ->  results/runs.csv, results/summary.csv"""
import math
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import pandas as pd
from scipy import stats

from health_model import Env, default_scenarios, run_once

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / 'results'
RES.mkdir(exist_ok=True)
SEED0, REPS = 31400, 30


def _job(args):
    env, sc, seed = args
    return run_once(env, sc, seed)


def run_all(env=None, scenarios=None, reps=REPS, seed0=SEED0, processes=None):
    env = env or Env()
    scenarios = scenarios or default_scenarios()
    jobs = [(env, sc, seed0 + r) for sc in scenarios for r in range(reps)]
    with Pool(processes) as pool:
        rows = pool.map(_job, jobs, chunksize=4)
    return pd.DataFrame(rows)


METRICS = ['k1_mttd', 'k1_p90', 'k2_detect_share', 'k3_false_per_day', 'k4_avail', 'k5_equiv_min', 'k6_probe_share_pct',
           'k7_cost', 'probes_per_day', 'restarts', 'false_restarts', 'mttd_crash', 'mttd_deg', 'mttd_db',
           'n_faults', 'n_crash', 'n_deg', 'n_db', 'det_crash', 'det_deg', 'det_db', 'severe_min']


def summarize(df):
    """Среднее по прогонам и полуширина 95%-го доверительного интервала."""
    rows = []
    for name, g in df.groupby('scenario', sort=False):
        row = {'scenario': name}
        n = len(g)
        tq = stats.t.ppf(0.975, n - 1)
        for m in METRICS:
            v = g[m].dropna()
            row[m] = v.mean() if len(v) else float('nan')
            row[m + '_hw'] = tq * v.std(ddof=1) / math.sqrt(len(v)) if len(v) > 1 else float('nan')
        rows.append(row)
    return pd.DataFrame(rows)


if __name__ == '__main__':
    t0 = time.time()
    df = run_all()
    df.to_csv(RES / 'runs.csv', index=False)
    s = summarize(df)
    s.to_csv(RES / 'summary.csv', index=False)
    print(len(df), 'прогонов за', round(time.time() - t0, 1), 'с')
    print(s[['scenario', 'k1_mttd', 'k2_detect_share', 'k3_false_per_day', 'k4_avail', 'k5_equiv_min', 'k6_probe_share_pct', 'k7_cost']].round(4).to_string())
