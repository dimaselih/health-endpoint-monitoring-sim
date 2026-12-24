# -*- coding: utf-8 -*-
"""Имитационная модель шаблона мониторинга конечных точек проверки работоспособности
(Health Endpoint Monitoring pattern).

Облачное приложение состоит из N экземпляров за балансировщиком и общей зависимости (база данных).
Система мониторинга регулярно опрашивает конечную точку /health каждого экземпляра из M локаций,
оценивает ответ (код, время отклика, таймаут) и по правилу «k подряд неудачных раундов» исключает
экземпляр из ротации балансировщика, после чего запускается устранение сбоя
(автоматический перезапуск / переключение зависимости либо вызов оператора).

Ядро – дискретно-событийная модель (календарь событий на heapq). Время измеряется в секундах.
"""
import heapq
import math
import random
from dataclasses import dataclass, field, replace
from typing import Optional, List

# --------------------------------------------------------------------------- распределения

def draw(spec, rng):
    """Случайная величина по описанию распределения (kind, параметры...)."""
    kind = spec[0]
    if kind == 'const':
        return float(spec[1])
    if kind == 'exp':
        return rng.expovariate(1.0 / spec[1])
    if kind == 'lognorm':                      # (медиана, sigma логарифма)
        return rng.lognormvariate(math.log(spec[1]), spec[2])
    if kind == 'gamma':                        # (форма, масштаб)
        return rng.gammavariate(spec[1], spec[2])
    if kind == 'uniform':
        return rng.uniform(spec[1], spec[2])
    raise ValueError(f'неизвестное распределение {kind}')


def mean_of(spec):
    kind = spec[0]
    if kind == 'const':
        return float(spec[1])
    if kind == 'exp':
        return float(spec[1])
    if kind == 'lognorm':
        return spec[1] * math.exp(spec[2] ** 2 / 2)
    if kind == 'gamma':
        return spec[1] * spec[2]
    if kind == 'uniform':
        return (spec[1] + spec[2]) / 2
    raise ValueError(kind)


# --------------------------------------------------------------------------- параметры

@dataclass
class Env:
    """Параметры среды: приложение, потоки отказов, длительности, стоимость (неизменны для всех сценариев)."""
    n_inst: int = 4                       # число экземпляров приложения
    user_rps: float = 40.0                # поток пользовательских запросов, 1/с
    crash_mtbf_d: float = 10.0            # среднее время между крушениями экземпляра, сут
    deg_mtbf_d: float = 6.0               # среднее время между деградациями экземпляра, сут
    db_mtbf_d: float = 20.0               # среднее время между отказами БД, сут
    deg_duration: tuple = ('lognorm', 25 * 60, 0.7)     # длительность деградации (самовосстановление), с
    deg_factor: tuple = ('uniform', 3.0, 15.0)          # во сколько раз растёт время отклика при деградации
    deg_user_fail: float = 0.35           # доля пользовательских запросов, неуспешных при деградации
    db_duration: tuple = ('lognorm', 12 * 60, 0.8)      # длительность отказа БД, с
    restart: tuple = ('lognorm', 90, 0.4)               # длительность перезапуска экземпляра, с
    failover: tuple = ('lognorm', 180, 0.4)             # длительность переключения на резервную БД, с
    notify: tuple = ('lognorm', 30, 0.5)                # задержка оповещения оператора, с
    operator: tuple = ('lognorm', 12 * 60, 0.6)         # время реакции оператора, с
    discovery: tuple = ('exp', 30 * 60)                 # обнаружение сбоя пользователями (крушение, БД), с
    discovery_deg: tuple = ('exp', 60 * 60)             # обнаружение деградации пользователями, с
    probe_rt: tuple = ('lognorm', 0.08, 0.45)           # время отклика /health здорового экземпляра, с
    db_rt: tuple = ('gamma', 2.5, 0.012)                # добавка времени глубокой проверки (запрос к БД), с
    db_timeout: float = 1.0               # таймаут проверки БД внутри глубокой проверки, с
    p_net: float = 0.004                  # вероятность потери/таймаута пробы по вине сети
    warmup_d: float = 1.0                 # разгон, сут
    window_d: float = 30.0                # окно наблюдения, сут
    tail_d: float = 1.0                   # добавка на завершение исходов когорты, сут
    # экономика (учебные значения)
    loss_per_min: float = 4000.0          # потери от полной недоступности, у.е./мин
    false_alarm_cost: float = 1200.0      # стоимость разбора ложной тревоги, у.е.
    probe_price_shallow: float = 0.0015   # цена одной поверхностной проверки, у.е.
    probe_price_deep: float = 0.0040      # цена одной глубокой проверки (с нагрузкой на БД), у.е.
    # служебное
    random_faults: bool = True            # False – только отказы из списка scripted (для тестов)
    scripted: Optional[list] = None       # [{'t':..., 'kind': 'crash'|'deg'|'db', 'inst': i, 'dur':..., 'factor':...}]
    phase_zero: bool = False              # True – фазы зондов равны нулю (для тестов)


@dataclass
class Scenario:
    """Параметры конфигурации мониторинга."""
    name: str
    title: str = ''
    monitoring: bool = True               # False – мониторинга нет, сбой находят пользователи
    check: str = 'shallow'                # 'shallow' – поверхностная проверка, 'deep' – проверка зависимостей
    interval: float = 60.0                # период опроса T, с
    threshold: int = 3                    # k – число подряд неудачных раундов до признания неработоспособным
    recover: int = 2                      # r – число подряд успешных раундов для возврата в ротацию
    timeout: float = 2.0                  # таймаут пробы, с
    rt_limit: Optional[float] = 0.5       # порог времени отклика, с (None – критерий отключён)
    locations: int = 1                    # M – число локаций опроса
    quorum: Optional[int] = None          # сколько локаций должны сообщить о неудаче (по умолчанию большинство)
    remediation: str = 'manual'           # 'manual' – вызов оператора, 'auto' – автоматическое устранение
    failover: bool = False                # переключение на резервную БД при отказе зависимости

    def q(self):
        return self.quorum if self.quorum else self.locations // 2 + 1


# --------------------------------------------------------------------------- моделирование

UP, DEG, DOWN, RST = 'UP', 'DEG', 'DOWN', 'RST'
# приоритеты событий с одинаковым временем (меньше – раньше)
PRIO = {'fault': 0, 'db_start': 0, 'deg_end': 1, 'db_end': 1, 'rst_done': 1, 'fo_done': 1,
        'round': 2, 'discover': 3, 'operator': 3, 'probe': 4, 'end': 9}


class Simulation:
    def __init__(self, env: Env, sc: Scenario, seed: int, record: bool = False):
        self.env, self.sc, self.seed, self.record = env, sc, seed, record
        N = env.n_inst
        self.rng_f = [random.Random(seed * 100003 + 11 * i + 1) for i in range(N)]   # отказы экземпляров
        self.rng_d = random.Random(seed * 100003 + 7001)                               # отказы БД
        self.rng_p = random.Random(seed * 100003 + 7002)                               # пробы и фазы
        self.rng_r = random.Random(seed * 100003 + 7003)                               # устранение
        self.t = 0.0
        self.t_warm = env.warmup_d * 86400.0
        self.t_win_end = self.t_warm + env.window_d * 86400.0
        self.t_end = self.t_win_end + env.tail_d * 86400.0
        self.cal = []
        self.cnt = 0
        self.state = [UP] * N
        self.factor = [1.0] * N
        self.epoch = [0] * N
        self.marked = [True] * N          # True – экземпляр в ротации балансировщика
        self.fails = [0] * N
        self.succ = [0] * N
        self.cur_fault = [None] * N       # индекс текущего отказа экземпляра
        self.db_active = False
        self.db_eff = False               # отказ БД виден приложению (после переключения – False)
        self.db_fault = None
        self.faults = []
        self.f_cached = 0.0
        self.last_t = 0.0
        self.area = 0.0                   # интеграл доли неуспешных запросов в окне, с
        self.severe = 0.0                 # время, когда не обслуживается больше половины запросов, с
        self.probes = 0
        self.false_alarms = 0
        self.restarts = 0
        self.false_restarts = 0
        self.rounds_fail = 0
        self.trace = []
        self.segments = []                # для графиков: (inst, t0, t1, state)
        self._seg_start = [(0.0, UP)] * N
        self.marks = []                   # (t, inst, 'down'/'up')

    # ------------------------------------------------------------ календарь
    def push(self, t, kind, *data):
        self.cnt += 1
        heapq.heappush(self.cal, (t, PRIO[kind], self.cnt, kind, data))

    def log(self, msg):
        if self.record:
            self.trace.append((round(self.t, 3), msg))

    # ------------------------------------------------------------ пользовательская нагрузка
    def _fail_share(self, i):
        s = self.state[i]
        if s == UP:
            return 0.0
        if s == DEG:
            return self.env.deg_user_fail
        return 1.0

    def _recompute(self):
        if self.db_eff:
            self.f_cached = 1.0
            return
        pool = [i for i in range(self.env.n_inst) if self.marked[i]]
        if not pool:
            self.f_cached = 1.0
        else:
            self.f_cached = sum(self._fail_share(i) for i in pool) / len(pool)

    def _acc(self, t):
        lo, hi = max(self.last_t, self.t_warm), min(t, self.t_win_end)
        if hi > lo:
            self.area += self.f_cached * (hi - lo)
            if self.f_cached >= 0.5:
                self.severe += hi - lo
        self.last_t = t

    def _set_state(self, i, st, t):
        if self.record:
            t0, s0 = self._seg_start[i]
            self.segments.append((i, t0, t, s0))
            self._seg_start[i] = (t, st)
        self.state[i] = st
        self.epoch[i] += 1

    # ------------------------------------------------------------ отказы
    def _schedule_next_fault(self, i, t):
        env = self.env
        if not env.random_faults:
            return
        lc, ld = 1.0 / (env.crash_mtbf_d * 86400), 1.0 / (env.deg_mtbf_d * 86400)
        rng = self.rng_f[i]
        gap = rng.expovariate(lc + ld)
        kind = 'crash' if rng.random() < lc / (lc + ld) else 'deg'
        dur = draw(env.deg_duration, rng) if kind == 'deg' else 0.0
        fac = draw(env.deg_factor, rng) if kind == 'deg' else 1.0
        self.push(t + gap, 'fault', i, kind, dur, fac, self.epoch[i])

    def _new_fault(self, kind, inst, t):
        rec = {'id': len(self.faults), 'kind': kind, 'inst': inst, 't0': t, 'det': None, 'acted': False,
               'in_win': self.t_warm <= t < self.t_win_end, 'fix': None}
        self.faults.append(rec)
        env = self.env
        spec = env.discovery_deg if kind == 'deg' else env.discovery
        self.push(t + draw(spec, self.rng_r), 'discover', rec['id'])
        return rec

    def on_fault(self, t, i, kind, dur, fac, ep):
        if ep != self.epoch[i] or self.state[i] != UP:
            return
        rec = self._new_fault(kind, i, t)
        self.cur_fault[i] = rec['id']
        if kind == 'crash':
            self._set_state(i, DOWN, t)
            self.log(f'экземпляр {i}: крушение')
        else:
            self.factor[i] = fac
            self._set_state(i, DEG, t)
            self.push(t + dur, 'deg_end', i, self.epoch[i], rec['id'])
            self.log(f'экземпляр {i}: деградация x{fac:.1f}, {dur / 60:.1f} мин')
        self._recompute()

    def on_deg_end(self, t, i, ep, fid):
        if ep != self.epoch[i]:
            return
        self._set_state(i, UP, t)
        self.faults[fid]['fix'] = t
        self.cur_fault[i] = None
        self.log(f'экземпляр {i}: деградация завершилась сама')
        self._schedule_next_fault(i, t)
        self._recompute()

    def on_db_start(self, t, dur):
        if self.db_active:
            return
        rec = self._new_fault('db', -1, t)
        self.db_active = self.db_eff = True
        self.db_fault = rec['id']
        self.push(t + dur, 'db_end', rec['id'])
        self.log(f'отказ БД на {dur / 60:.1f} мин')
        self._recompute()

    def on_db_end(self, t, fid):
        self.db_active = self.db_eff = False
        self.faults[fid]['fix'] = t
        self.db_fault = None
        self.log('БД восстановлена')
        self._recompute()
        if self.env.random_faults:
            gap = self.rng_d.expovariate(1.0 / (self.env.db_mtbf_d * 86400))
            self.push(t + gap, 'db_start', draw(self.env.db_duration, self.rng_d))

    # ------------------------------------------------------------ устранение
    def start_restart(self, t, i, fid=None):
        self.restarts += 1
        if fid is None and self.state[i] == UP:
            self.false_restarts += 1
        if fid is not None:
            self.faults[fid]['acted'] = True
        self._set_state(i, RST, t)
        self.push(t + draw(self.env.restart, self.rng_r), 'rst_done', i, self.epoch[i], fid)
        self.log(f'экземпляр {i}: перезапуск')
        self._recompute()

    def on_rst_done(self, t, i, ep, fid):
        if ep != self.epoch[i]:
            return
        self._set_state(i, UP, t)
        self.factor[i] = 1.0
        if fid is not None:
            self.faults[fid]['fix'] = t
        self.cur_fault[i] = None
        self.log(f'экземпляр {i}: перезапуск завершён')
        self._schedule_next_fault(i, t)
        self._recompute()

    def start_failover(self, t, fid):
        rec = self.faults[fid]
        if rec['acted'] or self.db_fault != fid:
            return
        rec['acted'] = True
        self.push(t + draw(self.env.failover, self.rng_r), 'fo_done', fid)
        self.log('запущено переключение на резервную БД')

    def on_fo_done(self, t, fid):
        if self.db_fault == fid:
            self.db_eff = False
            self.log('переключение на резервную БД завершено')
            self._recompute()

    def on_discover(self, t, fid):
        """Сбой обнаружили пользователи: оператор приступает через время реакции."""
        rec = self.faults[fid]
        if rec['fix'] is not None or rec['acted']:
            return
        self.push(t + draw(self.env.operator, self.rng_r), 'operator', fid)

    def on_operator(self, t, fid):
        rec = self.faults[fid]
        if rec['fix'] is not None or rec['acted']:
            return
        if rec['kind'] == 'db':
            if self.sc.failover:
                self.start_failover(t, fid)
        else:
            i = rec['inst']
            if self.cur_fault[i] == fid:
                self.start_restart(t, i, fid)

    # ------------------------------------------------------------ мониторинг
    def probe_once(self, i):
        env, sc, rng = self.env, self.sc, self.rng_p
        if rng.random() < env.p_net:
            return False, sc.timeout, 'net'
        st = self.state[i]
        if st in (DOWN, RST):
            return False, sc.timeout, 'down'
        base = draw(env.probe_rt, rng)
        if st == DEG:
            base *= self.factor[i]
        if sc.check == 'deep':
            if self.db_eff:
                d = base + env.db_timeout
                if d > sc.timeout:
                    return False, sc.timeout, 'timeout'
                return False, d, 'dep'
            base += draw(env.db_rt, rng)
        if base > sc.timeout:
            return False, sc.timeout, 'timeout'
        if sc.rt_limit is not None and base > sc.rt_limit:
            return False, base, 'slow'
        return True, base, 'ok'

    def on_probe(self, t, i):
        sc = self.sc
        self.push(t + sc.interval, 'probe', i)
        n_fail, dmax, cause = 0, 0.0, 'local'
        for _ in range(sc.locations):
            ok, d, why = self.probe_once(i)
            dmax = max(dmax, d)
            if not ok:
                n_fail += 1
                if why == 'dep':
                    cause = 'dep'
        if self.t_warm <= t < self.t_win_end:
            self.probes += sc.locations
        self.push(t + dmax, 'round', i, n_fail >= sc.q(), cause)

    def on_round(self, t, i, fail, cause):
        sc = self.sc
        if fail:
            self.fails[i] += 1
            self.succ[i] = 0
            if self.t_warm <= t < self.t_win_end:
                self.rounds_fail += 1
            if self.marked[i] and self.fails[i] >= sc.threshold:
                self.mark_down(t, i, cause)
        else:
            self.succ[i] += 1
            self.fails[i] = 0
            if (not self.marked[i]) and self.succ[i] >= sc.recover:
                self.marked[i] = True
                self.marks.append((t, i, 'up'))
                self.log(f'экземпляр {i}: возвращён в ротацию')
                self._recompute()

    def mark_down(self, t, i, cause):
        sc, env = self.sc, self.env
        self.marked[i] = False
        self.marks.append((t, i, 'down'))
        self._recompute()
        fid = self.cur_fault[i]
        true_det = False
        if fid is not None:
            rec = self.faults[fid]
            if rec['det'] is None:
                rec['det'] = t
            true_det = True
        elif self.db_eff and sc.check == 'deep':
            rec = self.faults[self.db_fault]
            if rec['det'] is None:
                rec['det'] = t
            true_det = True
            fid = self.db_fault
        if not true_det and self.t_warm <= t < self.t_win_end:
            self.false_alarms += 1
        self.log(f'экземпляр {i}: исключён из ротации ({"сбой" if true_det else "ложная тревога"}, причина {cause})')
        if sc.remediation == 'auto':
            if cause == 'dep':
                if fid is not None and self.faults[fid]['kind'] == 'db' and sc.failover:
                    self.start_failover(t, fid)
            else:
                if self.state[i] != RST:
                    self.start_restart(t, i, self.cur_fault[i])
        else:   # manual: оповещение и вызов оператора (при ложной тревоге действий нет)
            if true_det:
                delay = draw(env.notify, self.rng_r) + draw(env.operator, self.rng_r)
                self.push(t + delay, 'operator', fid)

    # ------------------------------------------------------------ прогон
    def run(self):
        env, sc = self.env, self.sc
        N = env.n_inst
        for i in range(N):
            self._schedule_next_fault(i, 0.0)
            if sc.monitoring:
                phase = 0.0 if env.phase_zero else self.rng_p.uniform(0, sc.interval)
                self.push(phase, 'probe', i)
        if env.random_faults:
            gap = self.rng_d.expovariate(1.0 / (env.db_mtbf_d * 86400))
            self.push(gap, 'db_start', draw(env.db_duration, self.rng_d))
        for ev in (env.scripted or []):
            if ev['kind'] == 'db':
                self.push(ev['t'], 'db_start', ev['dur'])
            else:
                self.push(ev['t'], 'fault', ev['inst'], ev['kind'], ev.get('dur', 0.0), ev.get('factor', 1.0), 0)
        self.push(self.t_end, 'end')
        handlers = {'fault': self.on_fault, 'deg_end': self.on_deg_end, 'db_start': self.on_db_start,
                    'db_end': self.on_db_end, 'rst_done': self.on_rst_done, 'fo_done': self.on_fo_done,
                    'round': self.on_round, 'discover': self.on_discover, 'operator': self.on_operator,
                    'probe': self.on_probe}
        while self.cal:
            t, _, _, kind, data = heapq.heappop(self.cal)
            if kind == 'end':
                self._acc(min(t, self.t_win_end))
                break
            self._acc(t)
            self.t = t
            handlers[kind](t, *data)
        if self.record:
            for i in range(N):
                t0, s0 = self._seg_start[i]
                self.segments.append((i, t0, self.t_end, s0))
        return self.metrics()

    # ------------------------------------------------------------ показатели
    def metrics(self):
        env, sc = self.env, self.sc
        W = env.window_d * 86400.0
        f_win = [f for f in self.faults if f['in_win']]
        out = {'scenario': sc.name, 'seed': self.seed}
        for kind, key in (('crash', 'crash'), ('deg', 'deg'), ('db', 'db')):
            fs = [f for f in f_win if f['kind'] == kind]
            det = [f['det'] - f['t0'] for f in fs if f['det'] is not None]
            out[f'n_{key}'] = len(fs)
            out[f'det_{key}'] = len(det)
            out[f'mttd_{key}'] = sum(det) / len(det) if det else float('nan')
        det_all = [f['det'] - f['t0'] for f in f_win if f['det'] is not None]
        out['n_faults'] = len(f_win)
        out['n_detected'] = len(det_all)
        out['k2_detect_share'] = len(det_all) / len(f_win) if f_win else float('nan')
        out['k1_mttd'] = sum(det_all) / len(det_all) if det_all else float('nan')
        sd = sorted(det_all)
        out['k1_p90'] = sd[int(0.9 * (len(sd) - 1))] if sd else float('nan')
        out['k3_false_per_day'] = self.false_alarms / env.window_d
        out['false_alarms'] = self.false_alarms
        out['k4_avail'] = 1.0 - self.area / W
        out['k5_equiv_min'] = self.area / 60.0
        out['severe_min'] = self.severe / 60.0
        out['probes'] = self.probes
        out['probes_per_day'] = self.probes / env.window_d
        out['k6_probe_share_pct'] = 100.0 * self.probes / (env.user_rps * W)
        price = env.probe_price_deep if sc.check == 'deep' else env.probe_price_shallow
        out['cost_probes'] = self.probes * price
        out['cost_downtime'] = out['k5_equiv_min'] * env.loss_per_min
        out['cost_false'] = self.false_alarms * env.false_alarm_cost
        out['k7_cost'] = out['cost_probes'] + out['cost_downtime'] + out['cost_false']
        out['restarts'] = self.restarts
        out['false_restarts'] = self.false_restarts
        return out


def run_once(env: Env, sc: Scenario, seed: int, record: bool = False):
    sim = Simulation(env, sc, seed, record)
    res = sim.run()
    return (res, sim) if record else res


# --------------------------------------------------------------------------- сценарии эксперимента

def default_scenarios() -> List[Scenario]:
    S = Scenario
    B = dict(check='shallow', interval=60.0, threshold=3, locations=1, remediation='manual')
    sc = [
        S('A', 'Без мониторинга: сбой находят пользователи', monitoring=False),
        S('B', 'Базовая: поверхностная проверка, T=60 с, k=3, 1 локация, оператор', **B),
        S('C', 'T=30 с', **{**B, 'interval': 30.0}),
        S('D', 'T=15 с', **{**B, 'interval': 15.0}),
        S('E', 'T=5 с', **{**B, 'interval': 5.0}),
        S('F', 'T=120 с', **{**B, 'interval': 120.0}),
        S('G', 'k=1', **{**B, 'threshold': 1}),
        S('H', 'k=2', **{**B, 'threshold': 2}),
        S('I', 'k=5', **{**B, 'threshold': 5}),
        S('J', 'Глубокая проверка, оператор, переключение БД', **{**B, 'check': 'deep', 'failover': True}),
        S('K', '3 локации (кворум 2)', **{**B, 'locations': 3}),
        S('L', '5 локаций (кворум 3)', **{**B, 'locations': 5}),
        S('M', 'Автоперезапуск (поверхностная проверка)', **{**B, 'remediation': 'auto'}),
        S('N', 'Глубокая проверка + автоустранение + переключение БД', **{**B, 'check': 'deep', 'remediation': 'auto', 'failover': True}),
        S('O', 'N + 3 локации, T=30 с', **{**B, 'check': 'deep', 'remediation': 'auto', 'failover': True, 'locations': 3, 'interval': 30.0}),
        S('P', 'N + 3 локации, T=15 с', **{**B, 'check': 'deep', 'remediation': 'auto', 'failover': True, 'locations': 3, 'interval': 15.0}),
        S('Q', 'N + 3 локации, T=15 с, k=2', **{**B, 'check': 'deep', 'remediation': 'auto', 'failover': True, 'locations': 3, 'interval': 15.0, 'threshold': 2}),
        S('R', 'N + 3 локации, T=10 с, k=2', **{**B, 'check': 'deep', 'remediation': 'auto', 'failover': True, 'locations': 3, 'interval': 10.0, 'threshold': 2}),
        S('S', 'Агрессивная: 1 локация, T=15 с, k=1', **{**B, 'check': 'deep', 'remediation': 'auto', 'failover': True, 'interval': 15.0, 'threshold': 1}),
        S('T', 'O без критерия времени отклика', **{**B, 'check': 'deep', 'remediation': 'auto', 'failover': True, 'locations': 3, 'interval': 30.0, 'rt_limit': None}),
        S('U', 'Q с периодом 7 с', **{**B, 'check': 'deep', 'remediation': 'auto', 'failover': True, 'locations': 3, 'interval': 7.0, 'threshold': 2}),
    ]
    return sc


if __name__ == '__main__':
    import time
    t0 = time.time()
    env = Env()
    for s in default_scenarios()[:3]:
        r = run_once(env, s, 1)
        print(s.name, {k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items() if k in ('k1_mttd', 'k2_detect_share', 'k3_false_per_day', 'k4_avail', 'k7_cost', 'probes_per_day')})
    print('время', round(time.time() - t0, 2), 'с')
