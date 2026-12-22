# -*- coding: utf-8 -*-
"""Проверка модели: детерминированные контрольные трассы и сравнение с аналитическим расчётом."""
import json
import math
import sys
from dataclasses import replace
from multiprocessing import Pool
from pathlib import Path

from scipy import integrate, stats

from health_model import Env, Scenario, run_once, mean_of, Simulation

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / 'results'
RES.mkdir(exist_ok=True)

T975_29 = 2.045


# --------------------------------------------------------------------------- детерминированные тесты

def det_env(**kw):
    """Среда без случайности: постоянные времена, нулевые потери сети, отказы только из списка."""
    base = dict(n_inst=1, warmup_d=0.0, window_d=0.1, tail_d=0.05, p_net=0.0, random_faults=False, phase_zero=True,
                probe_rt=('const', 0.08), db_rt=('const', 0.03), db_timeout=1.0,
                restart=('const', 90), notify=('const', 30), operator=('const', 600), failover=('const', 180),
                discovery=('const', 1e9), discovery_deg=('const', 1e9), deg_user_fail=0.35)
    base.update(kw)
    return Env(**base)


def deterministic_tests():
    rows = []

    def add(name, desc, expected, actual, tol=1e-6):
        ok = abs(expected - actual) <= tol
        rows.append({'test': name, 'desc': desc, 'expected': expected, 'actual': actual, 'ok': bool(ok)})

    # Т1. Крушение единственного экземпляра, автоперезапуск
    env = det_env(scripted=[{'t': 1000.0, 'kind': 'crash', 'inst': 0}])
    sc = Scenario('t1', interval=60, threshold=3, locations=1, remediation='auto', timeout=2.0)
    r, sim = run_once(env, sc, 1, record=True)
    f = sim.faults[0]
    add('Т1', 'время обнаружения крушения (T=60, k=3, таймаут 2 с), с', 142.0, f['det'] - f['t0'])
    add('Т1', 'недоступность N=1: от отказа до возврата в ротацию, с', 320.08, sim.area, 1e-6)
    add('Т1', 'число перезапусков', 1, sim.restarts)

    # Т2. То же при двух экземплярах: пока сбой не обнаружен, не выполняется половина запросов
    env = det_env(n_inst=2, scripted=[{'t': 1000.0, 'kind': 'crash', 'inst': 0}])
    r, sim = run_once(env, sc, 1, record=True)
    add('Т2', 'недоступность N=2: 0,5 × время обнаружения, с', 71.0, sim.area, 1e-6)

    # Т3. Ручное реагирование: оповещение 30 с + реакция оператора 600 с + перезапуск 90 с
    scm = Scenario('t3', interval=60, threshold=3, locations=1, remediation='manual', timeout=2.0)
    r, sim = run_once(env, scm, 1, record=True)
    ret = [m for m in sim.marks if m[2] == 'up'][0][0]
    add('Т3', 'возврат экземпляра в ротацию при ручном устранении, с', 1980.08, ret, 1e-6)
    add('Т3', 'недоступность при N=2 не зависит от способа устранения, с', 71.0, sim.area, 1e-6)

    # Т4. Отказ БД: глубокая проверка, автоматическое переключение на резервную БД
    env = det_env(n_inst=2, scripted=[{'t': 1000.0, 'kind': 'db', 'dur': 3600.0}])
    scd = Scenario('t4', check='deep', interval=60, threshold=3, locations=1, remediation='auto', failover=True, timeout=2.0)
    r, sim = run_once(env, scd, 1, record=True)
    f = sim.faults[0]
    add('Т4', 'время обнаружения отказа БД (проба 0,08 + таймаут БД 1,0), с', 141.08, f['det'] - f['t0'], 1e-6)
    add('Т4', 'недоступность до возврата экземпляров в ротацию, с', 440.11, sim.area, 1e-6)
    add('Т4', 'перезапусков при отказе зависимости нет (причина «dep»)', 0, sim.restarts)

    # Т5. Поверхностная проверка не видит отказ БД
    sch = Scenario('t5', check='shallow', interval=60, threshold=3, locations=1, remediation='auto', failover=True)
    r, sim = run_once(env, sch, 1, record=True)
    add('Т5', 'отказ БД не обнаружен поверхностной проверкой', 0, 0 if sim.faults[0]['det'] is None else 1)
    add('Т5', 'пользователи не получают ответов весь отказ (3600 с)', 3600.0, sim.area, 1e-6)

    # Т6. Деградация: время отклика 0,08 × 10 = 0,8 с превышает порог 0,5 с
    env = det_env(scripted=[{'t': 1000.0, 'kind': 'deg', 'inst': 0, 'dur': 3600.0, 'factor': 10.0}])
    r, sim = run_once(env, sc, 1, record=True)
    f = sim.faults[0]
    add('Т6', 'время обнаружения деградации (3 раунда по 0,8 с), с', 140.8, f['det'] - f['t0'], 1e-6)
    add('Т6', 'недоступность: 0,35 до обнаружения и полная до возврата, с', 228.56, sim.area, 1e-6)

    # Т7. Ложных срабатываний без отказов и потерь сети нет; число проб точное
    env = det_env(n_inst=4, window_d=1.0, tail_d=0.0)
    sc7 = Scenario('t7', interval=30, threshold=1, locations=3, remediation='auto')
    r = run_once(env, sc7, 1)
    add('Т7', 'ложные срабатывания при p_net = 0', 0, r['false_alarms'])
    add('Т7', 'число проб за сутки: N · M · 86400 / T', 4 * 3 * 2880, r['probes'])
    return rows


# --------------------------------------------------------------------------- аналитические оценки

def p_slow(env, sc):
    """P(время отклика здорового экземпляра > порога) для поверхностной/глубокой проверки."""
    if sc.rt_limit is None:
        return 0.0
    mu, sg = math.log(env.probe_rt[1]), env.probe_rt[2]
    th = sc.rt_limit
    if sc.check == 'shallow':
        return 1.0 - stats.norm.cdf((math.log(th) - mu) / sg)
    k, s = env.db_rt[1], env.db_rt[2]
    f = lambda y: stats.gamma.pdf(y, k, scale=s) * stats.norm.cdf((math.log(max(th - y, 1e-12)) - mu) / sg)
    cdf, _ = integrate.quad(f, 0, th, limit=200)
    return 1.0 - cdf


def p_round_fail(env, sc):
    """Вероятность неудачного раунда здорового экземпляра."""
    p = env.p_net + (1 - env.p_net) * p_slow(env, sc)
    M, q = sc.locations, sc.q()
    return sum(math.comb(M, j) * p ** j * (1 - p) ** (M - j) for j in range(q, M + 1))


def false_alarm_rate_per_day(env, sc):
    """Ожидаемое число ложных тревог в сутки: серия из k неудач начинается с вероятностью p^k (1-p) на раунд;
    после срабатывания нужно ещё r успешных раундов, поэтому число срабатываний уменьшается: lam/(1 + lam*r)."""
    p = p_round_fail(env, sc)
    lam = p ** sc.threshold * (1 - p)
    per_round = lam / (1 + lam * sc.recover)
    return env.n_inst * (86400.0 / sc.interval) * per_round


def mttd_crash(env, sc):
    return sc.interval * (sc.threshold - 0.5) + sc.timeout


def mttd_db_deep(env, sc):
    return sc.interval * (1.0 / (env.n_inst + 1) + sc.threshold - 1) + mean_of(env.probe_rt) + env.db_timeout


def recovery_lag(env, sc):
    """Задержка возврата в ротацию после перезапуска, с."""
    return sc.interval * (sc.recover - 0.5) + mean_of(env.probe_rt)


# --------------------------------------------------------------------------- стохастические проверки

def _run(args):
    env, sc, seed = args
    return run_once(env, sc, seed)


def _ci(vals):
    vals = [v for v in vals if v == v]
    n = len(vals)
    m = sum(vals) / n
    s = math.sqrt(sum((v - m) ** 2 for v in vals) / (n - 1))
    t = stats.t.ppf(0.975, n - 1)
    return m, t * s / math.sqrt(n)


def analytic_checks(pool, reps=30):
    rows = []
    # 1. Время обнаружения крушения: T(k - 1/2) + таймаут
    for T, k in ((60, 3), (30, 3), (15, 2), (10, 2)):
        env = Env(crash_mtbf_d=1.0, deg_mtbf_d=1e6, db_mtbf_d=1e6, p_net=0.0)
        sc = Scenario('v1', interval=T, threshold=k, locations=1, remediation='auto')
        res = pool.map(_run, [(env, sc, 32200 + i) for i in range(reps)])
        m, h = _ci([r['mttd_crash'] for r in res])
        th = mttd_crash(env, sc)
        rows.append({'check': 'MTTD крушения, с', 'config': f'T={T} с, k={k}', 'theory': th, 'sim': m, 'half': h,
                     'ok': bool(abs(m - th) <= h)})
    # 1б. Контрольная серия: уточнение при T=30 с (300 прогонов)
    env = Env(crash_mtbf_d=1.0, deg_mtbf_d=1e6, db_mtbf_d=1e6, p_net=0.0)
    sc = Scenario('v1b', interval=30, threshold=3, locations=1, remediation='auto')
    res = pool.map(_run, [(env, sc, 40000 + i) for i in range(300)])
    m, h = _ci([r['mttd_crash'] for r in res])
    th = mttd_crash(env, sc)
    rows.append({'check': 'MTTD крушения, с (300 прогонов)', 'config': 'T=30 с, k=3', 'theory': th, 'sim': m, 'half': h,
                 'ok': bool(abs(m - th) <= h)})
    # 2. Время обнаружения отказа БД (глубокая проверка): T(1/(N+1) + k - 1) + отклик + таймаут БД
    for T, k in ((60, 3), (30, 2)):
        env = Env(crash_mtbf_d=1e6, deg_mtbf_d=1e6, db_mtbf_d=0.5, p_net=0.0, db_duration=('const', 3 * 3600))
        sc = Scenario('v2', check='deep', interval=T, threshold=k, locations=1, remediation='auto', failover=False)
        res = pool.map(_run, [(env, sc, 32300 + i) for i in range(reps)])
        m, h = _ci([r['mttd_db'] for r in res])
        th = mttd_db_deep(env, sc)
        rows.append({'check': 'MTTD отказа БД (глубокая), с', 'config': f'T={T} с, k={k}, N=4', 'theory': th, 'sim': m, 'half': h,
                     'ok': bool(abs(m - th) <= h)})
    # 3. Ложные срабатывания: N (86400/T) p^k (1-p)
    for T, k, M in ((60, 1, 1), (60, 2, 1), (30, 1, 3)):
        env = Env(crash_mtbf_d=1e6, deg_mtbf_d=1e6, db_mtbf_d=1e6, p_net=0.004, window_d=30.0)
        sc = Scenario('v3', interval=T, threshold=k, locations=M, remediation='manual')
        res = pool.map(_run, [(env, sc, 32400 + i) for i in range(reps)])
        m, h = _ci([r['k3_false_per_day'] for r in res])
        th = false_alarm_rate_per_day(env, sc)
        rows.append({'check': 'ложные тревоги, 1/сут', 'config': f'T={T} с, k={k}, M={M}', 'theory': th, 'sim': m, 'half': h,
                     'ok': bool(abs(m - th) <= h)})
    # 4. Недоступность: N=4 – λ · MTTD; N=1 – λD/(1+λD)
    for N, T, k in ((4, 30, 3), (4, 60, 3), (1, 30, 3)):
        env = Env(n_inst=N, crash_mtbf_d=1.0 if N == 1 else 2.0, deg_mtbf_d=1e6, db_mtbf_d=1e6, p_net=0.0, window_d=30.0)
        sc = Scenario('v4', interval=T, threshold=k, locations=1, remediation='auto')
        res = pool.map(_run, [(env, sc, 32500 + i) for i in range(reps)])
        m, h = _ci([1.0 - r['k4_avail'] for r in res])
        lam = 1.0 / (env.crash_mtbf_d * 86400.0)
        if N == 1:
            D = mttd_crash(env, sc) + mean_of(env.restart) + recovery_lag(env, sc)
            th = lam * D / (1 + lam * D)
        else:
            th = lam * mttd_crash(env, sc)
        rows.append({'check': 'недоступность запросов 1 − K4', 'config': f'N={N}, T={T} с, k={k}', 'theory': th, 'sim': m, 'half': h,
                     'ok': bool(abs(m - th) <= h)})
    # 5. Число проб
    env = Env(crash_mtbf_d=1e6, deg_mtbf_d=1e6, db_mtbf_d=1e6)
    sc = Scenario('v5', interval=30, threshold=3, locations=3)
    r = run_once(env, sc, 1)
    th = env.n_inst * 3 * 30 * 86400 / 30
    rows.append({'check': 'число проб за окно', 'config': 'N=4, M=3, T=30 с', 'theory': th, 'sim': r['probes'], 'half': 4 * 3, 'ok': bool(abs(r['probes'] - th) <= 12)})
    return rows


if __name__ == '__main__':
    det = deterministic_tests()
    for r in det:
        print('OK ' if r['ok'] else 'FAIL', r['test'], r['desc'], r['expected'], r['actual'])
    with Pool(16) as pool:
        ana = analytic_checks(pool)
    for r in ana:
        print('OK ' if r['ok'] else 'FAIL', r['check'], r['config'], round(r['theory'], 5), round(r['sim'], 5), '±', round(r['half'], 5))
    (RES / 'verify.json').write_text(json.dumps({'deterministic': det, 'analytic': ana}, ensure_ascii=False, indent=1), encoding='utf-8')
