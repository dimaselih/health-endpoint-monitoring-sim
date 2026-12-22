# -*- coding: utf-8 -*-
"""Оценка законов распределения по учебным выборкам (экспоненциальный, логнормальный, гамма).

Для четырёх случайных величин модели формируются независимые учебные выборки по 300 значений
(начальное число 890517), отдельно от основного эксперимента. Параметры оцениваются методом
максимального правдоподобия, сравниваются AIC и статистика Колмогорова – Смирнова; p-значение
находится параметрическим бутстрэпом (499 повторов).
"""
import json
import math
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / 'results'
RES.mkdir(exist_ok=True)
plt.rcParams['font.family'] = 'Arial'

N = 300
B = 499
SEED = 890517

# «истинные» законы генератора учебных выборок (проектные параметры модели)
TRUTH = {
    'probe_rt': ('Время отклика /health здорового экземпляра, с', lambda g, n: g.lognormal(math.log(0.08), 0.45, n)),
    'db_rt': ('Добавка времени глубокой проверки (запрос к БД), с', lambda g, n: g.gamma(2.5, 0.012, n)),
    'restart': ('Длительность перезапуска экземпляра, с', lambda g, n: g.lognormal(math.log(90), 0.4, n)),
    'db_dur': ('Длительность отказа БД, мин', lambda g, n: g.lognormal(math.log(12), 0.8, n)),
}


def fit(kind, x):
    if kind == 'exp':
        return (float(np.mean(x)),)
    if kind == 'lognorm':
        lx = np.log(x)
        return (float(np.mean(lx)), float(np.std(lx)))
    if kind == 'gamma':
        a, _, sc = stats.gamma.fit(x, floc=0)
        return (float(a), float(sc))
    raise ValueError(kind)


def dist(kind, par):
    if kind == 'exp':
        return stats.expon(scale=par[0])
    if kind == 'lognorm':
        return stats.lognorm(s=par[1], scale=math.exp(par[0]))
    return stats.gamma(par[0], scale=par[1])


def sample(kind, par, n, g):
    if kind == 'exp':
        return g.exponential(par[0], n)
    if kind == 'lognorm':
        return g.lognormal(par[0], par[1], n)
    return g.gamma(par[0], par[1], n)


def ks_stat(x, d):
    xs = np.sort(x)
    cdf = d.cdf(xs)
    i = np.arange(1, len(xs) + 1)
    return float(max(np.max(i / len(xs) - cdf), np.max(cdf - (i - 1) / len(xs))))


def analyse():
    gen = np.random.default_rng(SEED)
    out = {}
    fig, axes = plt.subplots(2, 2, figsize=(11, 7.5))
    names = {'exp': 'экспоненциальный', 'lognorm': 'логнормальный', 'gamma': 'гамма'}
    colors = {'exp': '#d98c1f', 'lognorm': '#1f7a3f', 'gamma': '#2c6fbb'}
    for ax, (key, (title, maker)) in zip(axes.flatten(), TRUTH.items()):
        x = maker(gen, N)
        k_params = {'exp': 1, 'lognorm': 2, 'gamma': 2}
        info = {'title': title, 'n': N, 'mean': float(x.mean()), 'sd': float(x.std(ddof=1)), 'cv': float(x.std(ddof=1) / x.mean()),
                'ci': float(stats.t.ppf(0.975, N - 1) * x.std(ddof=1) / math.sqrt(N)), 'min': float(x.min()), 'max': float(x.max()),
                'median': float(np.median(x)), 'fits': {}}
        xs = np.sort(x)
        ax.step(xs, np.arange(1, N + 1) / N, where='post', color='k', lw=1.4, label='выборка, n=300')
        for kind in ('exp', 'lognorm', 'gamma'):
            par = fit(kind, x)
            d = dist(kind, par)
            ll = float(np.sum(d.logpdf(x)))
            aic = 2 * k_params[kind] - 2 * ll
            D = ks_stat(x, d)
            cnt = 0
            for _ in range(B):
                xb = sample(kind, par, N, gen)
                try:
                    pb = fit(kind, xb)
                    Db = ks_stat(xb, dist(kind, pb))
                except Exception:
                    continue
                if Db >= D:
                    cnt += 1
            p = (cnt + 1) / (B + 1)
            info['fits'][kind] = {'par': par, 'aic': aic, 'D': D, 'p': p}
            grid = np.linspace(xs[0], xs[-1], 300)
            ax.plot(grid, d.cdf(grid), color=colors[kind], lw=1.2, label=names[kind])
        best = min(info['fits'], key=lambda k: info['fits'][k]['aic'])
        info['best_aic'] = best
        out[key] = info
        ax.set_title(title, fontsize=9)
        ax.set_ylabel('F(x)'); ax.grid(alpha=.3); ax.legend(fontsize=8, loc='lower right')
    fig.tight_layout()
    fig.savefig(RES / 'fig_fit.png', dpi=150)
    plt.close(fig)
    (RES / 'fit_results.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    return out


if __name__ == '__main__':
    r = analyse()
    for k, v in r.items():
        print(k, round(v['mean'], 4), round(v['sd'], 4), round(v['cv'], 3), v['best_aic'])
        for kind, f in v['fits'].items():
            print('   ', kind, [round(p, 4) for p in f['par']], round(f['aic'], 1), round(f['D'], 4), round(f['p'], 3))
