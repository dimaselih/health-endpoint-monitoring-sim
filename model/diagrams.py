# -*- coding: utf-8 -*-
"""Диаграммы для пояснительной записки (matplotlib)."""
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Polygon, Rectangle, Circle, Ellipse

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / 'results'
RES.mkdir(exist_ok=True)
plt.rcParams['font.family'] = 'Arial'

BLUE, GREEN, ORANGE, GREY, RED, WHITE = '#dbe8f7', '#dff3e3', '#fde7cf', '#eeeeee', '#f9d9d9', '#ffffff'


def canvas(w, h, xl, yl):
    fig, ax = plt.subplots(figsize=(w, h))
    ax.set_xlim(0, xl); ax.set_ylim(0, yl); ax.axis('off')
    return fig, ax


def box(ax, x, y, w, h, text, fc=WHITE, fs=9, bold=False, ec='#222', ls='-'):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle='round,pad=0.02,rounding_size=0.12', fc=fc, ec=ec, lw=1.2, ls=ls))
    ax.text(x + w / 2, y + h / 2, text, ha='center', va='center', fontsize=fs, fontweight='bold' if bold else 'normal', linespacing=1.25)


def arrow(ax, p, q, text='', fs=8, dashed=False, off=(0, 0.1), ha='center', color='#222'):
    ax.annotate('', xy=q, xytext=p, arrowprops=dict(arrowstyle='-|>', lw=1.2, color=color, ls='--' if dashed else '-', shrinkA=0, shrinkB=0))
    if text:
        ax.text((p[0] + q[0]) / 2 + off[0], (p[1] + q[1]) / 2 + off[1], text, fontsize=fs, ha=ha, va='bottom', color=color, linespacing=1.15)


def line(ax, pts, dashed=False, color='#222'):
    xs, ys = zip(*pts)
    ax.plot(xs, ys, color=color, lw=1.2, ls='--' if dashed else '-')


def diamond(ax, cx, cy, w, h, text, fs=8.5, fc='#fff7e0'):
    ax.add_patch(Polygon([(cx, cy + h / 2), (cx + w / 2, cy), (cx, cy - h / 2), (cx - w / 2, cy)], fc=fc, ec='#222', lw=1.2))
    ax.text(cx, cy, text, ha='center', va='center', fontsize=fs, linespacing=1.2)


# ------------------------------------------------------------------ 1.1 диаграмма деятельности
def fig_activity():
    fig, ax = canvas(11.5, 8.4, 23, 16.6)
    lanes = [('Система мониторинга', 0.2, 8.4), ('Конечная точка /health', 8.6, 5.8), ('Балансировщик', 14.4, 4.4), ('Оператор / автоустранение', 18.8, 4.0)]
    for name, x, w in lanes:
        ax.add_patch(Rectangle((x, 0.2), w, 16.2, fc='#fafafa', ec='#777', lw=1))
        ax.text(x + w / 2, 15.9, name, ha='center', va='center', fontsize=9.5, fontweight='bold')
    # дорожка 1
    ax.add_patch(Circle((2.5, 15.0), 0.3, fc='#222'))
    box(ax, 0.4, 12.6, 4.2, 1.5, 'Каждые T секунд:\nпроба из M локаций', fc=BLUE, fs=8.5)
    arrow(ax, (2.5, 14.7), (2.5, 14.1))
    box(ax, 0.4, 9.4, 4.2, 1.5, 'Оценить пробы: код,\nтаймаут, порог отклика', fc=BLUE, fs=8.5)
    diamond(ax, 2.5, 7.0, 4.2, 2.2, 'Неудачных\n>= q локаций?', fs=8)
    arrow(ax, (2.5, 9.4), (2.5, 8.1))
    box(ax, 5.4, 6.2, 3.0, 1.6, 'Успехов +1,\nнеудач = 0;\nуспехов >= r?', fc=BLUE, fs=8)
    arrow(ax, (4.6, 7.0), (5.4, 7.0), 'нет', off=(0, 0.1), fs=8)
    box(ax, 0.4, 3.9, 4.2, 1.5, 'Неудач +1,\nуспехов = 0', fc=BLUE, fs=8.5)
    arrow(ax, (2.5, 5.9), (2.5, 5.4), 'да', off=(0.12, 0), ha='left', fs=8)
    diamond(ax, 2.5, 2.0, 3.6, 1.8, 'Неудач >= k?', fs=8)
    arrow(ax, (2.5, 3.9), (2.5, 2.9))
    # дорожка 2
    box(ax, 9.0, 12.6, 5.0, 1.5, 'Проверить процесс; при глубокой\nпроверке запрос к БД', fc=GREEN, fs=8.5)
    arrow(ax, (4.6, 13.35), (9.0, 13.35), 'GET /health', off=(0, 0.12), fs=8)
    box(ax, 9.0, 9.4, 5.0, 1.5, 'Вернуть код 200 или 503\nи время отклика', fc=GREEN, fs=8.5)
    arrow(ax, (11.5, 12.6), (11.5, 10.9))
    arrow(ax, (9.0, 10.15), (4.6, 10.15), 'ответ', off=(0, 0.12), fs=8)
    # дорожка 3
    box(ax, 14.8, 6.5, 3.6, 1.8, 'Распределять запросы\nна работоспособные\nэкземпляры', fc=ORANGE, fs=8)
    box(ax, 14.8, 1.2, 3.6, 1.6, 'Исключить экземпляр\nиз ротации', fc=ORANGE, fs=8.5)
    arrow(ax, (4.3, 2.0), (14.8, 2.0), 'да', off=(0, 0.12), fs=8)
    arrow(ax, (8.4, 7.0), (14.8, 7.4), 'да: вернуть в ротацию', off=(-0.2, 0.15), fs=7.5)
    # дорожка 4
    box(ax, 19.0, 1.2, 3.6, 1.6, 'Оповестить; перезапуск\nили переключение БД', fc=RED, fs=8)
    arrow(ax, (18.4, 2.0), (19.0, 2.0))
    box(ax, 19.0, 6.5, 3.6, 1.8, 'Сбой устранён,\nпробы снова\nуспешны', fc=GREEN, fs=8.5)
    arrow(ax, (20.8, 2.8), (20.8, 6.5))
    line(ax, [(19.0, 9.9), (14.0, 9.9)], dashed=True, color='#555')
    line(ax, [(20.8, 8.3), (20.8, 9.9), (19.0, 9.9)], dashed=True, color='#555')
    arrow(ax, (14.2, 9.9), (14.0, 9.9), '', color='#555')
    fig.savefig(RES / 'fig_activity.png', dpi=170, bbox_inches='tight'); plt.close(fig)


# ------------------------------------------------------------------ 1.2 диаграмма последовательности
def fig_sequence():
    fig, ax = canvas(11.5, 7.0, 23, 14)
    names = ['Система\nмониторинга', 'Экземпляр\n/health', 'База\nданных', 'Балансировщик', 'Оператор /\nавтоустранение']
    xs = [2.0, 6.5, 11.0, 15.3, 20.2]
    for x, n in zip(xs, names):
        box(ax, x - 1.5, 12.3, 3.0, 1.4, n, fc=BLUE, fs=8.5, bold=True)
        ax.plot([x, x], [0.4, 12.3], color='#888', lw=1, ls='--')

    def msg(i, j, y, t, dashed=False):
        arrow(ax, (xs[i], y), (xs[j], y), t, fs=7.8, dashed=dashed, off=(0, 0.12))
    msg(0, 1, 11.4, '1. GET /health')
    msg(1, 2, 10.5, '2. проверка зависимости (запрос к БД)')
    msg(2, 1, 9.6, '3. ответ / таймаут', dashed=True)
    msg(1, 0, 8.7, '4. 200 OK или 503 + время отклика', dashed=True)
    line(ax, [(xs[0], 7.9), (xs[0] + 1.0, 7.9), (xs[0] + 1.0, 7.3)]); arrow(ax, (xs[0] + 1.0, 7.3), (xs[0], 7.3))
    ax.text(xs[0] + 1.3, 7.45, '5. раунд неудачен (k раундов подряд)', fontsize=7.8)
    msg(0, 3, 6.4, '6. исключить экземпляр из ротации')
    msg(0, 4, 5.5, '7. оповещение о сбое')
    msg(4, 1, 4.6, '8. перезапуск (R)')
    msg(0, 1, 3.5, '9. пробы продолжаются')
    msg(1, 0, 2.6, '10. r успешных ответов подряд', dashed=True)
    msg(0, 3, 1.5, '11. вернуть экземпляр в ротацию')
    fig.savefig(RES / 'fig_sequence.png', dpi=170, bbox_inches='tight'); plt.close(fig)


# ------------------------------------------------------------------ 2.1 диаграмма состояний экземпляра
def fig_states():
    fig, ax = canvas(11.5, 5.6, 23, 11.2)
    ax.add_patch(Circle((1.0, 8.4), 0.35, fc='#222'))

    def st(x, y, w, h, t, fc):
        box(ax, x, y, w, h, t, fc=fc, fs=9.5, bold=True)
    st(2.6, 7.4, 4.2, 2.0, 'UP\nработает', GREEN)
    st(10.4, 7.4, 4.8, 2.0, 'DEG\nдеградация', ORANGE)
    st(2.6, 1.6, 4.2, 2.0, 'DOWN\nкрушение', RED)
    st(10.4, 1.6, 4.8, 2.0, 'RST\nперезапуск', GREY)
    arrow(ax, (1.35, 8.4), (2.6, 8.4))
    arrow(ax, (6.8, 8.7), (10.4, 8.7), 'деградация\n(в среднем раз в 6 сут)', off=(0, 0.1), fs=7.5)
    arrow(ax, (10.4, 8.1), (6.8, 8.1), 'самовосстановление', off=(0, -0.62), fs=7.5)
    arrow(ax, (4.7, 7.4), (4.7, 3.6), 'крушение\n(раз в 10 сут)', off=(0.1, 0), ha='left', fs=7.5)
    arrow(ax, (6.8, 2.6), (10.4, 2.6), 'устранение\nсбоя', off=(0, 0.1), fs=7.5)
    arrow(ax, (12.8, 7.4), (12.8, 3.6), 'перезапуск', off=(0.1, 0), ha='left', fs=7.5)
    arrow(ax, (10.4, 3.6), (6.8, 7.4), '')
    ax.text(8.0, 5.5, 'готов (R)', fontsize=7.5, rotation=0)
    # метки ротации
    box(ax, 17.2, 6.4, 5.2, 3.6, 'Отметка в балансировщике\n(независима от состояния)\n\nв ротации / исключён\n\nисключение: k неудач подряд\nвозврат: r успехов подряд', fc='#f4f8ff', fs=8)
    box(ax, 17.2, 1.2, 5.2, 3.3, 'Отказ базы данных\n(внешнее событие)\n\nвлияет на все экземпляры;\nвидна глубокой проверке;\nустраняется переключением', fc='#f4f8ff', fs=8)
    fig.savefig(RES / 'fig_states.png', dpi=170, bbox_inches='tight'); plt.close(fig)


# ------------------------------------------------------------------ 2.3 структурная схема
def fig_structure():
    fig, ax = canvas(11.5, 6.8, 23, 13.6)
    ax.add_patch(Rectangle((0.3, 0.4), 14.0, 12.7, fc='#f3f8ff', ec='#7a9cc6', lw=1, ls='--'))
    ax.text(0.6, 12.7, 'Облачное приложение', fontsize=9.5, fontweight='bold', color='#2d5a8e', va='top')
    box(ax, 0.8, 5.8, 3.2, 2.0, 'Пользователи\nпоток запросов', fc=GREY)
    box(ax, 5.0, 5.8, 3.0, 2.0, 'Балансировщик\nнагрузки', fc=ORANGE, bold=True)
    for k, y in enumerate([10.0, 7.4, 4.8, 2.2]):
        pass
    ys = [10.2, 7.7, 5.2, 2.7]
    for k, y in enumerate(ys):
        box(ax, 9.6, y, 3.4, 1.6, f'Экземпляр №{k + 1}\n(UP / DEG / DOWN / RST)', fc=GREEN, fs=8)
        arrow(ax, (8.0, 6.8), (9.6, y + 0.8), color='#555')
    arrow(ax, (4.0, 6.8), (5.0, 6.8))
    box(ax, 9.6, 0.5, 3.4, 1.4, 'База данных\n(зависимость)', fc=BLUE, bold=True, fs=8.5)
    for y in ys:
        ax.plot([13.0, 13.5, 13.5], [y + 0.8, y + 0.8, 1.2], color='#999', lw=0.8, ls=':')
    arrow(ax, (13.5, 1.2), (13.0, 1.2), color='#999')
    box(ax, 16.0, 9.4, 6.4, 3.0, 'Система мониторинга\nM локаций × N экземпляров\nпроба каждые T с\nправило «k подряд, r подряд»', fc=BLUE, bold=True, fs=8.5)
    box(ax, 16.0, 4.9, 6.4, 3.0, 'Решение\nисключить / вернуть в ротацию\nоповестить, перезапустить,\nпереключить БД', fc=RED, fs=8.5)
    box(ax, 16.0, 0.7, 6.4, 2.6, 'Показатели K1–K7\nобнаружение, ложные тревоги,\nдоступность, нагрузка, затраты', fc=GREY, fs=8.5)
    arrow(ax, (16.0, 10.6), (13.0, 10.9), 'GET /health', off=(0.3, 0.1), fs=7.5)
    arrow(ax, (19.2, 9.4), (19.2, 7.9))
    line(ax, [(16.0, 5.5), (6.5, 5.5)], color='#c0392b'); arrow(ax, (6.5, 5.5), (6.5, 5.8), color='#c0392b')
    ax.text(14.2, 5.6, 'исключение из ротации', fontsize=7.5, ha='center', color='#c0392b')
    arrow(ax, (19.2, 4.9), (19.2, 3.3))
    fig.savefig(RES / 'fig_structure.png', dpi=170, bbox_inches='tight'); plt.close(fig)


# ------------------------------------------------------------------ 3.1 блок-схема алгоритма
def fig_flow():
    fig, ax = canvas(11.0, 8.6, 22, 17.2)
    box(ax, 7.6, 15.8, 6.8, 1.0, 'Начало: параметры среды и сценария, seed', fc=GREY, fs=9)
    box(ax, 7.0, 13.9, 8.0, 1.3, 'Инициализация: календарь, состояния,\nпервые отказы и первые пробы', fc=WHITE, fs=9)
    box(ax, 7.0, 11.9, 8.0, 1.3, 'Извлечь ближайшее событие,\nобновить интегралы показателей', fc=BLUE, fs=9)
    diamond(ax, 11.0, 9.4, 6.6, 2.6, 'Время ≥ T_end?')
    box(ax, 7.0, 5.4, 8.0, 1.3, 'Вызвать обработчик события по типу', fc=BLUE, fs=9)
    box(ax, 7.6, 1.2, 6.8, 1.6, 'Расчёт показателей K1–K7,\nвозврат результата', fc=GREY, fs=9)
    arrow(ax, (11, 15.8), (11, 15.2)); arrow(ax, (11, 13.9), (11, 13.2)); arrow(ax, (11, 11.9), (11, 10.7))
    arrow(ax, (11, 8.1), (11, 6.7), 'нет', off=(0.15, 0), ha='left')
    arrow(ax, (14.3, 9.4), (20.0, 9.4), '', off=(0, 0.1)); ax.text(15.2, 9.55, 'да', fontsize=8); line(ax, [(20.0, 9.4), (20.0, 2.0), (14.4, 2.0)]); arrow(ax, (15, 2.0), (14.4, 2.0))
    hs = ['Отказ / отказ БД:\nизменить состояние,\nзапланировать следующий',
          'Проба: M локаций, оценить\nответы, запланировать\nследующую пробу',
          'Раунд завершён: счётчики,\nисключение / возврат,\nустранение сбоя',
          'Перезапуск, переключение,\nобнаружение пользователями,\nдействие оператора']
    for i, t in enumerate(hs):
        box(ax, 0.2, 14.4 - i * 3.6, 5.2, 2.6, t, fc=ORANGE, fs=8)
    line(ax, [(7.0, 6.05), (5.9, 6.05), (5.9, 15.7)], dashed=True, color='#777'); line(ax, [(5.9, 6.05), (5.9, 4.9)], dashed=True, color='#777')
    for i in range(4):
        arrow(ax, (5.9, 15.7 - i * 3.6), (5.4, 15.7 - i * 3.6), color='#777')
    line(ax, [(15.0, 6.05), (17.6, 6.05), (17.6, 12.55), (15.0, 12.55)], dashed=True, color='#777')
    arrow(ax, (15.6, 12.55), (15.0, 12.55), color='#777')
    ax.text(17.8, 7.2, 'следующее\nсобытие', fontsize=7.5, color='#555', ha='left')
    ax.set_ylim(0.4, 17.4)
    fig.savefig(RES / 'fig_flow.png', dpi=170, bbox_inches='tight'); plt.close(fig)


if __name__ == '__main__':
    fig_activity(); fig_sequence(); fig_states(); fig_structure(); fig_flow()
    print('диаграммы готовы')
