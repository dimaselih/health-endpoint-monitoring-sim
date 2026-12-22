# -*- coding: utf-8 -*-
"""Веб-приложение (Streamlit): модель шаблона мониторинга конечных точек проверки работоспособности."""
import math
from dataclasses import asdict, replace
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from health_model import Env, Scenario, default_scenarios, run_once

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / 'results'

st.set_page_config(page_title='Мониторинг конечных точек', layout='wide')
st.title('Модель шаблона мониторинга конечных точек проверки работоспособности')
st.caption('Дискретно-событийная модель: отказы экземпляров и зависимости, опрос /health, исключение из ротации, устранение сбоя')

SCEN = {s.name: s for s in default_scenarios()}
STATE_NAME = {'UP': 'работает', 'DEG': 'деградация', 'DOWN': 'крушение', 'RST': 'перезапуск'}
STATE_COLOR = {'работает': '#2e9e5b', 'деградация': '#e0a21f', 'крушение': '#c0392b', 'перезапуск': '#7a7f87'}

tab1, tab2 = st.tabs(['Один прогон', 'Эксперимент'])

# ------------------------------------------------------------------ один прогон
with tab1:
    c1, c2, c3 = st.columns(3)
    with c1:
        demo = st.query_params.get('demo')
        name = st.selectbox('Сценарий', list(SCEN), index=list(SCEN).index(demo) if demo in SCEN else 1, format_func=lambda k: f'{k}: {SCEN[k].title}')
        seed = st.number_input('Начальное число', value=31400, step=1)
    base = SCEN[name]
    with c2:
        interval = st.number_input('Период опроса T, с', 1.0, 600.0, float(base.interval), step=1.0)
        threshold = st.number_input('Порог k (подряд неудачных раундов)', 1, 20, int(base.threshold))
        locations = st.number_input('Локаций опроса M', 1, 9, int(base.locations))
    with c3:
        check = st.selectbox('Тип проверки', ['shallow', 'deep'], index=['shallow', 'deep'].index(base.check),
                             format_func=lambda v: 'поверхностная' if v == 'shallow' else 'глубокая (с БД)')
        remediation = st.selectbox('Устранение сбоя', ['manual', 'auto'], index=['manual', 'auto'].index(base.remediation),
                                   format_func=lambda v: 'оператор' if v == 'manual' else 'автоматическое')
        failover = st.checkbox('Переключение на резервную БД', value=base.failover)
    c4, c5, c6 = st.columns(3)
    with c4:
        n_inst = st.number_input('Экземпляров приложения N', 1, 16, 4)
    with c5:
        p_net = st.number_input('Потери проб по вине сети', 0.0, 0.2, 0.004, step=0.001, format='%.3f')
    with c6:
        day = st.number_input('Сутки для графика состояний (с начала наблюдения)', 1, 30, int(st.query_params.get('day', 15)))
    if st.button('Запустить прогон', type='primary') or (demo in SCEN and 'run' not in st.session_state):
        sc = replace(base, interval=interval, threshold=int(threshold), locations=int(locations), check=check,
                     remediation=remediation, failover=failover, monitoring=base.monitoring)
        env = Env(n_inst=int(n_inst), p_net=p_net)
        res, sim = run_once(env, sc, int(seed), record=True)
        st.session_state['run'] = (res, sim, env, sc)

    if 'run' in st.session_state:
        res, sim, env, sc = st.session_state['run']
        st.subheader('Показатели прогона')
        k = st.columns(6)
        k[0].metric('K1 время обнаружения, с', f"{res['k1_mttd']:.0f}" if res['k1_mttd'] == res['k1_mttd'] else '—')
        k[1].metric('K2 обнаружено сбоев, %', f"{100 * res['k2_detect_share']:.1f}" if res['k2_detect_share'] == res['k2_detect_share'] else '—')
        k[2].metric('K3 ложных тревог в сутки', f"{res['k3_false_per_day']:.2f}")
        k[3].metric('K4 доступность запросов, %', f"{100 * res['k4_avail']:.3f}")
        k[4].metric('K5 эквивалентный простой, мин', f"{res['k5_equiv_min']:.1f}")
        k[5].metric('K7 затраты, тыс. руб.', f"{res['k7_cost'] / 1000:.0f}")

        t_day0 = (env.warmup_d + day - 1) * 86400.0
        t_day1 = t_day0 + 86400.0
        seg = pd.DataFrame([{'Экземпляр': f'№{i + 1}', 'Начало': max(t0, t_day0) / 3600.0 - env.warmup_d * 24 - (day - 1) * 24,
                             'Конец': min(t1, t_day1) / 3600.0 - env.warmup_d * 24 - (day - 1) * 24,
                             'Состояние': STATE_NAME[s]}
                            for (i, t0, t1, s) in sim.segments if t1 > t_day0 and t0 < t_day1])
        st.subheader(f'Состояния экземпляров в сутки {day}')
        if len(seg):
            chart = alt.Chart(seg).mark_bar(height=18).encode(
                x=alt.X('Начало:Q', title='Часы суток', scale=alt.Scale(domain=[0, 24])), x2='Конец:Q',
                y=alt.Y('Экземпляр:N', title=None),
                color=alt.Color('Состояние:N', scale=alt.Scale(domain=list(STATE_COLOR), range=list(STATE_COLOR.values()))),
                tooltip=['Экземпляр', 'Состояние'])
            st.altair_chart(chart, use_container_width=True)
        rows = [{'Время, мин от начала наблюдения': round((t - env.warmup_d * 86400.0) / 60.0, 2), 'Событие': msg}
                for (t, msg) in sim.trace if env.warmup_d * 86400.0 <= t < (env.warmup_d + env.window_d) * 86400.0]
        st.subheader('Журнал событий')
        st.dataframe(pd.DataFrame(rows), use_container_width=True, height=300)
        fl = pd.DataFrame([{'Тип': {'crash': 'крушение', 'deg': 'деградация', 'db': 'отказ БД'}[f['kind']],
                            'Экземпляр': f['inst'] + 1 if f['inst'] >= 0 else '—',
                            'Начало, мин': round((f['t0'] - env.warmup_d * 86400.0) / 60.0, 1),
                            'Обнаружен за, с': round(f['det'] - f['t0'], 1) if f['det'] is not None else None,
                            'Устранён за, мин': round((f['fix'] - f['t0']) / 60.0, 1) if f['fix'] is not None else None}
                           for f in sim.faults if f['in_win']])
        st.subheader('Отказы в окне наблюдения')
        st.dataframe(fl, use_container_width=True, height=260)
        st.download_button('Скачать показатели (CSV)', pd.DataFrame([res]).to_csv(index=False).encode('utf-8'), 'run.csv')

# ------------------------------------------------------------------ эксперимент
with tab2:
    st.write('Повторные прогоны выбранных сценариев с начальными числами seed, seed+1, …  '
             'Для повторения исследования: сценарии A–U, 400 прогонов, начальное число 31400.')
    chosen = st.multiselect('Сценарии', list(SCEN), default=['A', 'B', 'N', 'U'], format_func=lambda k: f'{k}: {SCEN[k].title}')
    reps = st.number_input('Число прогонов на сценарий', 1, 400, 10)
    seed0 = st.number_input('Первое начальное число', value=31400, step=1, key='s0')
    if st.button('Выполнить эксперимент') and chosen:
        rows = []
        bar = st.progress(0.0)
        env = Env()
        for j, nm in enumerate(chosen):
            for r in range(int(reps)):
                rows.append(run_once(env, SCEN[nm], int(seed0) + r))
            bar.progress((j + 1) / len(chosen))
        df = pd.DataFrame(rows)
        st.session_state['exp'] = df
    if 'exp' in st.session_state:
        df = st.session_state['exp']
        agg = df.groupby('scenario', sort=False)[['k1_mttd', 'k2_detect_share', 'k3_false_per_day', 'k4_avail',
                                                  'k5_equiv_min', 'k6_probe_share_pct', 'k7_cost']].mean().round(4)
        st.dataframe(agg, use_container_width=True)
        st.download_button('Скачать все прогоны (CSV)', df.to_csv(index=False).encode('utf-8'), 'runs.csv')
    if (RES / 'summary.csv').exists():
        with st.expander('Сохранённые результаты 8400 прогонов (сценарии A–U)'):
            st.dataframe(pd.read_csv(RES / 'summary.csv')[['scenario', 'k1_mttd', 'k2_detect_share', 'k3_false_per_day',
                                                           'k4_avail', 'k5_equiv_min', 'k6_probe_share_pct', 'k7_cost']].round(4),
                         use_container_width=True)
