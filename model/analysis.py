# -*- coding: utf-8 -*-
"""Графики и парные сравнения по результатам эксперимента (runs.csv)."""
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
from scipy import stats

from health_model import Env, default_scenarios, run_once

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / 'results'
plt.rcParams['font.family'] = 'Arial'

# целевые пороги выбора конфигурации
LIM = {'mttd': 60.0, 'false_day': 0.15, 'avail': 0.9995, 'probe_share': 5.0, 'detect': 0.95}


def load():
    runs = pd.read_csv(RES / 'runs.csv')
    summ = pd.read_csv(RES / 'summary.csv')
    return runs, summ


def hw(x):
    x = np.asarray(x, float)
    x = x[~np.isnan(x)]
    return stats.t.ppf(0.975, len(x) - 1) * x.std(ddof=1) / math.sqrt(len(x))


def fig_kpis(summ):
    names = list(summ['scenario'])
    x = np.arange(len(names))
    good = {'N', 'O', 'P', 'Q', 'R', 'U'}
    col = ['#1f7a3f' if n in good else ('#c0392b' if n in ('A', 'S', 'T', 'G') else '#2c6fbb') for n in names]
    fig, ax = plt.subplots(2, 2, figsize=(12.5, 7.6))
    # K1
    a = ax[0, 0]
    v = summ['k1_mttd'].fillna(0).values
    a.bar(x, v, yerr=summ['k1_mttd_hw'].fillna(0).values, color=col, capsize=2)
    a.axhline(LIM['mttd'], color='k', ls='--', lw=.9); a.text(len(x) - .5, LIM['mttd'] + 8, 'порог 60 с', ha='right', fontsize=8)
    a.set_title('K1. Среднее время обнаружения сбоя, с'); a.set_yscale('symlog', linthresh=100)
    a.text(0, 5, 'нет мон.', rotation=90, fontsize=7, va='bottom', ha='center')
    # K3
    a = ax[0, 1]
    a.bar(x, summ['k3_false_per_day'].values + 1e-3, yerr=None, color=col)
    a.set_yscale('log'); a.axhline(LIM['false_day'], color='k', ls='--', lw=.9)
    a.text(len(x) - .5, LIM['false_day'] * 1.4, 'порог 0,15 в сутки', ha='right', fontsize=8)
    a.set_title('K3. Ложные тревоги в сутки (логарифмическая шкала)')
    # K4
    a = ax[1, 0]
    a.bar(x, 100 * (1 - summ['k4_avail'].values), yerr=100 * summ['k4_avail_hw'].values, color=col, capsize=2)
    a.axhline(100 * (1 - LIM['avail']), color='k', ls='--', lw=.9)
    a.text(len(x) - .5, 100 * (1 - LIM['avail']) + 0.025, 'порог 0,05 %', ha='right', fontsize=8)
    a.set_title('Недоступность запросов 1 − K4, %')
    # K6
    a = ax[1, 1]
    a.bar(x, summ['k6_probe_share_pct'].values, color=col)
    a.axhline(LIM['probe_share'], color='k', ls='--', lw=.9); a.text(len(x) - .5, LIM['probe_share'] + .1, 'порог 5 %', ha='right', fontsize=8)
    a.set_title('K6. Нагрузка проб, % от потока пользователей')
    for aa in ax.flatten():
        aa.set_xticks(x); aa.set_xticklabels(names); aa.grid(axis='y', alpha=.3); aa.set_xlabel('Сценарий')
    fig.legend(handles=[Patch(color='#1f7a3f', label='автоустранение + глубокая проверка'), Patch(color='#c0392b', label='крайние варианты (A, G, S, T)'),
                        Patch(color='#2c6fbb', label='остальные')], loc='lower center', ncol=3, fontsize=9)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(RES / 'fig_kpis.png', dpi=150); plt.close(fig)


def fig_pareto(summ):
    fig, ax = plt.subplots(figsize=(9.2, 5.6))
    d = summ[(summ['scenario'] != 'A')]
    ax.scatter(d['k1_mttd'], d['k7_cost'] / 1000, s=45, color='#2c6fbb')
    for _, r in d.iterrows():
        ax.annotate(r['scenario'], (r['k1_mttd'], r['k7_cost'] / 1000), textcoords='offset points', xytext=(5, 4), fontsize=9)
    ax.set_yscale('log'); ax.set_xscale('log')
    ax.axvline(LIM['mttd'], color='k', ls='--', lw=.9); ax.text(LIM['mttd'] * 1.03, 2.5e3, 'K1 ≤ 60 с', fontsize=8)
    ax.set_xlabel('Среднее время обнаружения K1, с (лог. шкала)'); ax.set_ylabel('Суммарные затраты K7, тыс. у.е. за 30 сут (лог. шкала)')
    ax.set_title('Затраты и скорость обнаружения по сценариям'); ax.grid(alpha=.3, which='both')
    fig.tight_layout(); fig.savefig(RES / 'fig_pareto.png', dpi=150); plt.close(fig)


def paired(runs, a, b, col):
    """Парная разность b − a по общим начальным числам: среднее и полуширина 95 %-го интервала."""
    x = runs[runs.scenario == a].set_index('seed')[col]
    y = runs[runs.scenario == b].set_index('seed')[col]
    d = (y - x).dropna()
    return float(d.mean()), float(hw(d.values)), int(len(d))


FACTORS = [
    ('Период T 60 → 30 с', 'B', 'C'), ('Период T 60 → 15 с', 'B', 'D'), ('Период T 60 → 5 с', 'B', 'E'), ('Период T 60 → 120 с', 'B', 'F'),
    ('Порог k 3 → 1', 'B', 'G'), ('Порог k 3 → 2', 'B', 'H'), ('Порог k 3 → 5', 'B', 'I'),
    ('Глубокая проверка вместо поверхностной', 'B', 'J'), ('Локации 1 → 3', 'B', 'K'), ('Локации 1 → 5', 'B', 'L'),
    ('Автоустранение вместо оператора', 'B', 'M'), ('Глубокая проверка + автоустранение + переключение БД', 'B', 'N'),
    ('N → O: 3 локации и T = 30 с', 'N', 'O'), ('O → Q: T = 15 с и k = 2', 'O', 'Q'), ('Q → R: T = 10 с', 'Q', 'R'),
    ('R → U: T = 7 с', 'R', 'U'), ('Q → U: T = 7 с вместо 15 с', 'Q', 'U'), ('Q → S: 1 локация и k = 1', 'Q', 'S'), ('O → T: без критерия времени отклика', 'O', 'T'), ('Без мониторинга → базовая', 'A', 'B'),
]


def factor_table(runs):
    rows = []
    for name, a, b in FACTORS:
        row = {'factor': name, 'from': a, 'to': b}
        for col in ('k1_mttd', 'k2_detect_share', 'k3_false_per_day', 'k5_equiv_min', 'k7_cost'):
            m, h, n = paired(runs, a, b, col)
            row[col] = m; row[col + '_hw'] = h
        rows.append(row)
    return rows


def fig_run():
    """Хронология сутки прогона сценария U: крупным планом окна вокруг отказов (состояния, ротация, доля неуспешных запросов)."""
    import health_model as hm
    env = Env()
    sc = [s for s in default_scenarios() if s.name == 'U'][0]
    res, sim = run_once(env, sc, 31400, record=True)
    best, cnt = int(env.warmup_d), 0
    for d in range(int(env.warmup_d), int(env.warmup_d + env.window_d)):
        c = sum(1 for f in sim.faults if d * 86400 <= f['t0'] < (d + 1) * 86400)
        if c > cnt:
            best, cnt = d, c
    t0, t1 = best * 86400.0, (best + 1) * 86400.0
    starts = sorted(f['t0'] for f in sim.faults if t0 <= f['t0'] < t1)
    clusters = []
    for t in starts:
        if clusters and t - clusters[-1][1] < 3600:
            clusters[-1][1] = t
        else:
            clusters.append([t, t])
    clusters = clusters[:2]
    # доля неуспешных запросов по событиям
    sim2 = hm.Simulation(env, sc, 31400)
    ts, fs = [], []
    orig = sim2._recompute
    def rec():
        orig(); ts.append(sim2.t); fs.append(sim2.f_cached)
    sim2._recompute = rec
    sim2.run()
    tt, ff = np.array(ts), np.array(fs)
    colors = {'UP': '#2e9e5b', 'DEG': '#e0a21f', 'DOWN': '#c0392b', 'RST': '#7a7f87'}
    n = len(clusters)
    fig, axes = plt.subplots(2, n, figsize=(11.5 if n > 1 else 8.5, 5.8), gridspec_kw={'height_ratios': [3, 1.2]}, squeeze=False)
    for c, (ca, cb) in enumerate(clusters):
        w0, w1 = ca - 120.0, cb + 600.0
        ax0, ax1 = axes[0, c], axes[1, c]
        for (i, a, b, st) in sim.segments:
            if b > w0 and a < w1:
                ax0.barh(i, (min(b, w1) - max(a, w0)) / 60, left=(max(a, w0) - w0) / 60, color=colors[st], height=0.6)
        down_since = {}
        for (t, i, ev) in sim.marks:
            if ev == 'down':
                down_since[i] = t
            elif i in down_since:
                a, b = down_since.pop(i), t
                if b > w0 and a < w1:
                    ax0.barh(i + 0.42, (min(b, w1) - max(a, w0)) / 60, left=(max(a, w0) - w0) / 60, color='#222', height=0.12)
        for i, a in down_since.items():
            if a < w1:
                ax0.barh(i + 0.42, (w1 - max(a, w0)) / 60, left=(max(a, w0) - w0) / 60, color='#222', height=0.12)
        for f in sim.faults:
            if w0 <= f['t0'] < w1:
                x = (f['t0'] - w0) / 60
                ax0.plot([x], [f['inst'] if f['inst'] >= 0 else -0.7], marker='v', color='k', ms=6)
                if f['kind'] == 'db':
                    ax0.text(x + 0.3, -0.7, 'отказ БД', fontsize=8, va='center')
        ax0.set_yticks(range(env.n_inst)); ax0.set_yticklabels([f'Экземпляр №{i + 1}' for i in range(env.n_inst)] if c == 0 else [''] * env.n_inst)
        ax0.set_xlim(0, (w1 - w0) / 60); ax0.set_ylim(env.n_inst - 0.4, -1.1)
        ax0.set_title(f'Окно {c + 1}: с {((ca - t0) / 3600):.2f} ч суток', fontsize=9)
        ax0.set_xticklabels([])
        m = (tt >= w0) & (tt < w1)
        xs = np.concatenate([[0], (tt[m] - w0) / 60, [(w1 - w0) / 60]])
        prev = ff[tt < w0][-1] if (tt < w0).any() else 0
        ys = np.concatenate([[prev], ff[m], [ff[m][-1] if m.any() else prev]])
        ax1.step(xs, ys * 100, where='post', color='#c0392b')
        ax1.set_xlim(0, (w1 - w0) / 60); ax1.set_ylim(-3, 105); ax1.grid(alpha=.3)
        ax1.set_xlabel('Минуты от начала окна')
        if c == 0:
            ax1.set_ylabel('Неуспешных\nзапросов, %')
    axes[0, 0].legend(handles=[Patch(color=colors['UP'], label='работает'), Patch(color=colors['DEG'], label='деградация'),
                               Patch(color=colors['DOWN'], label='крушение'), Patch(color=colors['RST'], label='перезапуск'),
                               Patch(color='#222', label='исключён из ротации')], ncol=5, fontsize=8, loc='lower left', bbox_to_anchor=(0.0, 1.12))
    fig.tight_layout(); fig.savefig(RES / 'fig_run.png', dpi=150); plt.close(fig)
    lines = [(round((t - t0) / 60.0, 2), msg) for (t, msg) in sim.trace if t0 <= t < t1]
    (RES / 'trace_day.json').write_text(json.dumps({'day': best - int(env.warmup_d) + 1, 'events': lines}, ensure_ascii=False, indent=1), encoding='utf-8')
    return best - int(env.warmup_d) + 1, len(lines)


if __name__ == '__main__':
    runs, summ = load()
    fig_kpis(summ)
    fig_pareto(summ)
    ft = factor_table(runs)
    (RES / 'factors.json').write_text(json.dumps(ft, ensure_ascii=False, indent=1), encoding='utf-8')
    print('сутки для хронологии:', fig_run())
    for r in ft:
        print(r['factor'], round(r['k1_mttd'], 1), round(r['k3_false_per_day'], 3), round(r['k5_equiv_min'], 1), round(r['k7_cost']))
