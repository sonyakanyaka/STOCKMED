from datetime import date
from io import BytesIO
import calendar
import hashlib
from zipfile import ZipFile, ZIP_DEFLATED

import pandas as pd
import plotly.express as px
import streamlit as st

from inventory import (ITEMS, EVENTS, LOTS, WAREHOUSES, CATEGORIES, PRIORITIES,
                       analyze, allocate_budget, demo)

from ui_labels import LABELS, VALUES, display_table, localize_message
from demo_scenarios import SCENARIOS, make_scenario
from pilot_tools import compare_models, scenario_analysis, pilot_metrics, pilot_demo, PILOT_COLUMNS
from risk_ui import RISK_CSS, risk_cards_html, action_box_html
from forecast_ui import (balance_figure, events_figure, weekly_forecast, weekly_figure,
                         consumption_profile, overdue_deliveries, russian_axis, ru_month)

st.set_page_config(page_title="СТОКМЕД | MVP 0.3", page_icon=":material/inventory_2:", layout="wide")

st.markdown("""
<style>
:root {
    --sm-ink: #182c3b;
    --sm-muted: #526a79;
    --sm-accent: #176d83;
    --sm-border: #d7e5ed;
    --sm-surface: #ffffff;
    --sm-shadow: 0 5px 22px rgba(37,76,101,.055);
}
[data-testid="stAppViewContainer"] {background: #f2f7fa;}
[data-testid="stHeader"] {background: rgba(242,247,250,.94);}
.block-container {max-width: 1440px; padding-top: 3.3rem; padding-bottom: 3rem;}
[data-testid="stSidebar"] {background: #e7f0f5; border-right: 1px solid #d6e4ec;}
[data-testid="stSidebarContent"] {padding-top: .5rem;}
[data-testid="stSidebar"] h2, [data-testid="stSidebar"] h3 {font-size: 1.15rem; letter-spacing: -.025em;}
h1,h2,h3 {letter-spacing: -.025em;}
h2 {font-size: 1.55rem;}
h3 {font-size: 1.22rem;}
.sm-hero {
    position: relative; overflow: hidden; isolation:isolate;
    background: linear-gradient(118deg,#fff 5%,#f6fbfd 52%,#dceef4 100%);
    border: 1px solid #dce8ee; border-radius: 22px; box-shadow: var(--sm-shadow);
    padding: clamp(20px,3vw,38px); margin-bottom: .3rem;
}
.sm-hero::before {
    content:""; position:absolute; z-index:-1; width:380px; height:380px;
    right:-90px; top:-150px; border-radius:50%;
    background: radial-gradient(circle,#b8dce8 0%,rgba(184,220,232,0) 69%);
}
.sm-hero-inner {display:flex; align-items:center; justify-content:space-between; gap:28px; flex-wrap:wrap;}
.sm-brand {display:flex; gap:12px; align-items:center; margin-bottom:18px;}
.sm-logo {
    background:#e4f1f5; color:#176d83; border:1px solid #cde2e9;
    display:grid; place-items:center; width:44px; height:44px; border-radius:13px;
}
.sm-logo svg {width:25px; height:25px;}
.sm-wordmark {font-size:1.04rem; letter-spacing:.1em; font-weight:750; color:#183747;}
.sm-kicker {font-size:.72rem; color:#526a79; font-weight:650; letter-spacing:.075em;}
.sm-hero h1 {font-size:clamp(1.65rem,3vw,2.55rem); line-height:1.16; margin:0 0 11px; padding:0; color:#182c3b; max-width:790px;}
.sm-hero h1 span {color:#176d83;}
.sm-hero p {font-size:.98rem; color:#526a79; line-height:1.55; margin:0; max-width:680px;}
.sm-hero-tag {align-self:flex-start; border:1px solid #c8dfe8; background:#fff; color:#365a6a; border-radius:100px; padding:7px 13px; font-size:.78rem; font-weight:650; white-space:nowrap;}
.sm-steps {display:flex; flex-wrap:wrap; gap:8px 18px; margin-top:23px; padding-top:17px; border-top:1px solid #dce8ee; color:#365a6a; font-size:.86rem;}
.sm-steps span {display:flex; align-items:center; gap:7px;}
.sm-step-num {background:#e2eef3; color:#176d83; border-radius:50%; width:24px; height:24px; display:inline-grid; place-items:center; font-size:.74rem; font-weight:750;}
[data-testid="stMetric"] {
    background: var(--sm-surface); border:1px solid var(--sm-border); border-radius:16px;
    padding:16px 18px; min-height:104px; box-shadow:var(--sm-shadow);
}
[data-testid="stMetricLabel"] {font-weight:550;}
[data-testid="stMetricValue"] {font-variant-numeric:tabular-nums;}
.st-key-overview_metrics [data-testid="stColumn"]:nth-child(2) [data-testid="stMetric"] {border-top:3px solid #bb4148;}
.st-key-overview_metrics [data-testid="stColumn"]:nth-child(3) [data-testid="stMetric"] {border-top:3px solid #c68b28;}
.st-key-overview_metrics [data-testid="stColumn"]:nth-child(4) [data-testid="stMetric"] {border-top:3px solid #7d929e;}
[data-testid="stExpander"] details {background:#fff; border:1px solid var(--sm-border); border-radius:13px;}
[data-testid="stExpander"] summary {min-height:44px; font-weight:550;}
[data-testid="stDataFrame"] {background:#fff; border-radius:12px;}
[data-testid="stPlotlyChart"] {background:#fff; border:1px solid var(--sm-border); border-radius:16px; padding:5px; box-shadow:var(--sm-shadow);}
[data-testid="stAlert"] {border-radius:12px;}
[data-testid="stDownloadButton"] button, [data-testid="stButton"] button {
    min-height:44px; border-radius:11px; font-weight:600; cursor:pointer;
}
[data-testid="stDownloadButton"] button[kind="primary"] {
    background:#176d83; border-color:#176d83; color:white;
}
.st-key-main_navigation [data-testid="stButton"] button {
    min-height:76px; padding:13px 15px; border-radius:15px; width:100%;
    background:#fff; color:#234052; border:1px solid #ccdfe8; font-weight:650;
    box-shadow:0 3px 12px rgba(37,76,101,.04);
    transition:background .15s, border-color .15s, box-shadow .15s;
}
.st-key-main_navigation [data-testid="stButton"] button p {font-size:1.02rem; font-weight:650;}
.st-key-main_navigation [data-testid="stButton"] button:hover {
    background:#eaf5f8; border-color:#176d83; color:#164e60; box-shadow:0 4px 14px rgba(23,109,131,.10);
}
.st-key-main_navigation [data-testid="stButton"] button[kind="primary"] {
    background:#176d83; border-color:#176d83; color:#fff; box-shadow:0 4px 14px rgba(23,109,131,.19);
}
.st-key-main_navigation [data-testid="stButton"] button[kind="primary"]:hover {background:#125c70; color:#fff;}
button:focus-visible, summary:focus-visible {outline:3px solid #2795af !important; outline-offset:3px;}
.st-key-section_content {background:#fff; border:1px solid var(--sm-border); border-radius:20px; padding:clamp(13px,2.5vw,26px); box-shadow:var(--sm-shadow);}
.st-key-section_content [data-testid="stMetric"] {background:#f7fafc;}
.st-key-source_panel {background:#fff; border:1px solid var(--sm-border); border-radius:18px; padding:clamp(14px,2vw,24px); box-shadow:var(--sm-shadow);}
@media (max-width:640px) {
    .block-container {padding-top:3.1rem;}
    .sm-hero {border-radius:16px;}
    .sm-hero-inner {gap:12px;}
    .sm-steps {gap:10px;}
    .st-key-main_navigation [data-testid="stButton"] button {min-height:54px;}
}
@media (prefers-reduced-motion: reduce) { .st-key-main_navigation button {transition:none!important;} }
</style>
""", unsafe_allow_html=True)

st.markdown("""
<section class="sm-hero" aria-label="СТОКМЕД — аналитика лекарственного обеспечения">
  <div class="sm-hero-inner">
    <div>
      <div class="sm-brand">
        <div class="sm-logo" aria-hidden="true">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7l9-4 9 4v10l-9 4-9-4z"/><path d="M3 7l9 4 9-4M12 11v10M7.5 5l9 4"/></svg>
        </div>
        <div><div class="sm-wordmark">STOCKMED</div><div class="sm-kicker">ЛЕКАРСТВА · РАСХОДНИКИ · ОБОРУДОВАНИЕ</div></div>
      </div>
      <h1>Управление запасами.<br><span>Решения вовремя.</span></h1>
      <p>Прогнозируйте потребность, контролируйте риски и планируйте закупки по каждому складу в единой рабочей панели.</p>
    </div>
    <div class="sm-hero-tag">MVP 0.3 · два склада</div>
  </div>
  <div class="sm-steps" aria-label="Порядок работы">
    <span><b class="sm-step-num">1</b> Источник данных</span>
    <span><b class="sm-step-num">2</b> Результаты расчёта</span>
    <span><b class="sm-step-num">3</b> Раздел аналитики</span>
    <span><b class="sm-step-num">4</b> Отчёт и решение</span>
  </div>
</section>
""", unsafe_allow_html=True)

st.markdown("<style>" + RISK_CSS + "</style>", unsafe_allow_html=True)

st.warning("Демонстрационная версия: на публичном сайте используйте только синтетические данные. Решения принимает специалист. Для реального пилота необходима согласованная защищённая площадка.", icon=":material/info:")
def equipment_demo():
    st.subheader("Паллиативная служба · оборудование")
    st.caption("Учебный снимок на начало дня • все числа вымышлены • каждый аппарат имеет один статус")
    # Total, issued, repair, awaiting checks, reserved, additional requests.
    fleet = [
        ("Кислородный концентратор", 20, 12, 3, 2, 1, 4),
        ("Аспиратор", 16, 9, 1, 1, 2, 3),
        ("Пульсоксиметр", 30, 17, 2, 2, 1, 3),
        ("Аппарат НИВЛ", 10, 7, 1, 1, 1, 1),
        ("Инфузионный насос", 18, 11, 2, 1, 1, 2),
        ("Насос для энтерального питания", 14, 8, 2, 1, 1, 3),
        ("Небулайзер", 25, 14, 1, 2, 2, 4),
        ("Противопролежневый матрас", 22, 16, 1, 2, 1, 2),
    ]
    scenario = st.radio("Сценарий", ["Сегодня", "Спрос вырос", "После проверки"], horizontal=True)
    records = []
    for name,total,issued,repair,checks,reserved,requests in fleet:
        if scenario == "Спрос вырос":
            requests += 2
        if scenario == "После проверки":
            checks = 0
        free = total-issued-repair-checks-reserved
        gap = max(0,requests-free)
        records.append([name,total,issued,repair,checks,reserved,free,requests,gap])
    data = pd.DataFrame(records, columns=["Оборудование","Всего","Выдано","В ремонте","Проверка","Резерв","Доступно","Новые заявки, шт.","Не хватает"])
    st.caption({"Сегодня":"Новые заявки не включают резерв.", "Спрос вырос":"Дополнительно запрошено по две единицы каждого вида. Резерв сохранён.", "После проверки":"Модельный сценарий. Все ожидавшие проверки аппараты допущены к выдаче. Ремонт и резерв без изменений."}[scenario])
    name = st.selectbox("Вид оборудования", data.iloc[:,0].tolist())
    _,total,issued,repair,checks,reserved,free,requests,gap = data[data.iloc[:,0]==name].iloc[0].tolist()
    for col,title,value in zip(st.columns(4),["Всего","Доступно","Запрошено","Не хватает"],[total,free,requests,gap]):
        col.metric(title,value)
    st.write(f"Доступно {free} из {total}. Выдано {issued}, в ремонте {repair}, на проверке {checks}, в резерве {reserved}.")
    if gap:
        st.warning(f"Не хватает {gap} шт. Уточните сроки проверки и возврата, затем передайте незакрытую потребность ответственному.")
    elif free == requests:
        st.info("Заявки покрыты ровно. Свободных единиц после выдачи не останется.")
    else:
        st.success(f"После выполнения заявок останется {free-requests} шт.")
    st.caption("Расчёт по видам. Совместимость и готовность конкретного аппарата подтверждает специалист.")
    only = st.checkbox("Только виды с нехваткой")
    view = data[data["Не хватает"]>0] if only else data
    st.dataframe(view, hide_index=True, use_container_width=True)
    st.download_button("Скачать показанные строки · CSV", view.assign(Сценарий=scenario).to_csv(index=False,sep=";").encode("utf-8-sig"),"equipment_demo.csv")

area = st.segmented_control("Раздел склада", ["Стационар","Паллиативная служба","Оба склада · лекарства и расходники"], default="Оба склада · лекарства и расходники", key="area")
if not area:
    st.info("Выберите раздел склада.")
    st.stop()
if area == WAREHOUSES[1]:
    if st.radio("Направление", ["Оборудование", "Лекарства и расходники"], horizontal=True) == "Оборудование":
        equipment_demo()
        st.stop()
scope = area if area in WAREHOUSES else None

def scoped(tables):
    if not scope:
        return tables
    for frame in tables:
        if "warehouse" not in frame or not frame.warehouse.isin(WAREHOUSES).all():
            raise ValueError("Проверьте названия складов во всех таблицах.")
    return tuple(frame[frame.warehouse==scope].reset_index(drop=True) for frame in tables)

with st.sidebar:
    st.header(":material/tune: Настройки")
    st.caption("Параметры обеспеченности")
    st.caption("Меняйте параметры — прогноз обновляется автоматически.")
    as_of = st.date_input("Дата расчёта", date.today())
    stale = st.number_input("Допустимый возраст выгрузки, дней", 0, 90, 7)
    normal = st.number_input("Страховой период обычных позиций, дней", 0, 90, 7, help="Дополнительный запас на случай колебаний расхода.")
    critical = st.number_input("Страховой период критичных позиций, дней", 0, 90, 14, help="Задаётся отдельно для наиболее важных позиций.")
    expiry = st.number_input("Предупреждать об истечении срока за, дней", 1, 365, 60)
    excess = st.number_input("Горизонт избыточного запаса, дней", 1, 365, 90)
    st.divider()
    st.markdown("**Финансирование**")
    budget = st.number_input("Условный бюджет, ₽", 0.0, value=20000.0, step=1000.0)
    st.caption("Пороги демонстрационные; согласовать с заказчиком.")

def excel_bytes(tables):
    out = BytesIO()
    with pd.ExcelWriter(out, engine="openpyxl") as writer:
        for name, df in tables.items():
            safe = df.copy()
            # Prevent user-controlled spreadsheet formula injection.
            for c in safe.select_dtypes(include=["object", "string"]).columns:
                safe[c] = safe[c].map(lambda v: "'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")) else v)
            safe.to_excel(writer, sheet_name=name[:31], index=False)
    return out.getvalue()

def csv_bytes(df):
    return df.to_csv(index=False).encode("utf-8-sig")

def read_csv(f):
    return pd.read_csv(f, sep=None, engine="python", encoding="utf-8-sig", dtype={"item_id": str, "event_id": str, "lot_id": str})

with st.container(key="source_panel"):
    st.subheader("1. Выберите источник данных")
    mode = st.radio("Источник данных", ["Демонстрация", "Excel", "CSV"], horizontal=True,
                    format_func=lambda value: {"Демонстрация": "Демо-данные", "Excel": "Загрузить Excel", "CSV": "Загрузить CSV"}[value])
    scenario = st.selectbox("Демонстрационный сценарий / набор для скачивания", list(SCENARIOS),
                            format_func=lambda k: SCENARIOS[k][0], key="demo_scenario")
    sample = scoped(make_scenario(as_of, scenario))
    st.caption(SCENARIOS[scenario][1] + " 30 наименований на каждом складе; 36 месяцев истории (кроме намеренных пропусков в сценарии качества).")
    with st.expander(":material/download: Скачать выбранный набор Excel или CSV", expanded=False):
        st.caption(f"Дата снимка: {as_of:%d.%m.%Y}. Для проверки импорта установите эту же дату расчёта. Все данные вымышлены.")
        st.download_button("⬇ Скачать Excel (3 листа)", excel_bytes(dict(zip(("items", "events", "lots"), sample))), f"stockmed_{scenario}_{as_of}.xlsx", type="primary")
        archive = BytesIO()
        with ZipFile(archive, "w", ZIP_DEFLATED) as z:
            for file_key, frame in zip(("items", "events", "lots"), sample):
                z.writestr(file_key + ".csv", csv_bytes(frame))
        st.download_button("⬇ Скачать все 3 CSV (ZIP)", archive.getvalue(), f"stockmed_{scenario}_{as_of}_csv.zip", mime="application/zip")
        for file_key, frame, title in zip(("items", "events", "lots"), sample, ("Остатки и расход", "Поставки и заявки", "Серии и сроки годности")):
            st.download_button(f"⬇ {title} (CSV)", csv_bytes(frame), file_key+".csv")
        st.caption("В шаблонах сохранены технические названия полей для корректного импорта. Не переименовывайте их.")
        st.markdown("**items** — одна строка на код и склад; **events** — отдельные поставки и заявки; **lots** — серии текущего остатка. quantity_unit: base (единицы) или pack (упаковки). unit_price — цена базовой единицы. contract_available — только свободный объём договора, не заказанный ранее. additional_requests — отдельные заявки, не продублированные в events. История usage_ГГГГ_ММ — только завершённые месяцы. confirmed — подтверждено; planned — запланировано, но не подтверждено; requested — заявка; cancelled — отменено. Для отсутствующих поставок или серий используйте лист с заголовками без строк.")
try:
    if mode == "Демонстрация":
        items, events, lots = sample
        st.info(f"Демо: {SCENARIOS[scenario][0]}. {len(items)} пар позиция–склад, {items.item_id.nunique()} уникальных наименований. Данные не относятся к реальному учреждению.")
    elif mode == "Excel":
        f = st.file_uploader("Выберите Excel-файл с остатками, поставками и сериями", type=["xlsx"])
        if f is None:
            st.info("Скачайте шаблон выше, заполните его и загрузите сюда.")
            st.stop()
        book = pd.read_excel(f, sheet_name=None, dtype={"item_id": str, "event_id": str, "lot_id": str})
        items, events, lots = (book[s] for s in ("items", "events", "lots"))
    else:
        files = [st.file_uploader(title, type=["csv"], key=file_key) for file_key, title in zip(("items", "events", "lots"), ("1. Остатки и расход", "2. Поставки и заявки", "3. Серии и сроки годности"))]
        if not all(f is not None for f in files):
            st.info("Для расчёта загрузите все три CSV-файла. Если поставок или серий нет, используйте пустой шаблон с заголовками.")
            st.stop()
        items, events, lots = [read_csv(f) for f in files]
    items, events, lots = scoped((items,events,lots))
    if items.empty:
        raise ValueError("Для выбранного склада нет позиций.")
    with st.expander(":material/edit: Изменить прогноз и нормативы (необязательно)"):
        st.caption("Редактируйте только доступные ячейки. Изменения пересчитывают прогноз, но не изменяют исходный файл. При поправке потребности укажите причину.")
        for col in ("adjustment_pct", "adjustment_reason", "min_stock", "safety_days"):
            if col not in items:
                items[col] = None
        edit_cols = ["item_id", "item_name", "warehouse", "adjustment_pct", "adjustment_reason", "min_stock", "safety_days"]
        if not set(edit_cols).issubset(items.columns):
            raise ValueError("Новый формат требует кода позиции и склада. Старые файлы необходимо дополнить, не подставляя вымышленные даты.")
        editor_id = hashlib.sha256(items.to_csv(index=False).encode("utf-8")).hexdigest()[:16]
        edited = st.data_editor(items[edit_cols], disabled=edit_cols[:3], hide_index=True,
                                column_config={"item_id": "Код позиции", "item_name": "Наименование", "warehouse": "Склад",
                                               "adjustment_pct": st.column_config.NumberColumn("Поправка, %", min_value=-100, max_value=1000),
                                               "adjustment_reason": st.column_config.TextColumn("Причина корректировки"),
                                               "min_stock": st.column_config.NumberColumn("Минимум", min_value=0),
                                               "safety_days": st.column_config.NumberColumn("Буфер, дней", min_value=0, max_value=180)},
                                key=f"adjustments_{mode}_{scenario}_{as_of}_{editor_id}")
        items = items.copy()
        for col in edit_cols[3:]:
            items[col] = edited[col].values
    result, paths, histories, audit = analyze(items, events, lots, as_of, stale, normal, critical, expiry, excess)
except Exception as exc:
    st.error(f"Ошибка данных: {localize_message(str(exc))}")
    st.stop()

st.success("Расчёт выполнен. Данные готовы к анализу.", icon=":material/check_circle:")
st.subheader("2. Результаты расчёта")
with st.container(key="overview_metrics"):
    a,b,c,d = st.columns(4)
    a.metric("Позиций по складам", len(result))
    b.metric("🔴 Срочно", int(result.priority.eq("Красный").sum()))
    c.metric("🟡 Внимание", int(result.priority.eq("Жёлтый").sum()))
    d.metric("⚪ Требуют проверки", int(result.quality.ne("OK").sum()))
st.caption("Количество строк — пары код + склад, а не число уникальных препаратов. Разные единицы измерения не суммируются.")
st.subheader("3. Выберите раздел")
st.caption("Нажмите на крупную кнопку. Активный раздел выделен цветом.")
SECTIONS = [
    ("Панель руководителя", ":material/dashboard:", "Сводка рисков и рекомендации"),
    ("Разбор позиции", ":material/search:", "Подробный прогноз по складу"),
    ("Серии и качество", ":material/calendar_month:", "Сроки годности и качество данных"),
    ("Бюджет", ":material/account_balance_wallet:", "Распределение средств"),
    ("Проверка прогноза", ":material/monitoring:", "Точность на исторических данных"),
    ("Исходные данные", ":material/folder_open:", "Просмотр исходных таблиц"),
]
if "active_section" not in st.session_state:
    st.session_state.active_section = 0

def select_section(index):
    st.session_state.active_section = index

with st.container(key="main_navigation"):
    for start in (0, 3):
        cols = st.columns(3)
        for offset, col in enumerate(cols):
            index = start + offset
            name, symbol, hint = SECTIONS[index]
            with col:
                st.button(name, icon=symbol, help=hint, key=f"nav_{index}",
                          type="primary" if st.session_state.active_section == index else "secondary",
                          use_container_width=True, on_click=select_section, args=(index,))
active = st.session_state.active_section
st.caption(SECTIONS[active][2])
with st.container(key="section_content"):
    if active == 0:
        st.subheader("Что требует внимания")
        st.caption("🔴 Срочно  ·  🟡 Внимание  ·  🟢 Риски не выявлены  ·  ⚪ Проверить данные")
        st.markdown("**Фильтры списка**")
        f1, f2, f3 = st.columns(3)
        wh = f1.multiselect("Склад", [scope] if scope else list(WAREHOUSES), default=[scope] if scope else list(WAREHOUSES))
        cat = f2.multiselect("Категория", list(CATEGORIES), default=list(CATEGORIES))
        priorities = f3.multiselect("Приоритет", PRIORITIES, default=PRIORITIES, format_func=lambda p: VALUES["priority"].get(p, p))
        view = result[result.warehouse.isin(wh) & result.category.isin(cat) & result.priority.isin(priorities)]
        columns = {"priority":"Приоритет", "item_name":"Позиция", "warehouse":"Склад", "explanation":"Почему", "action":"Действие", "current_stock":"Остаток", "shortage_date":"Первый дефицит", "next_delivery":"Ближайшая поставка", "gap_days":"Дней до следующей поставки", "safety_stock":"Страховой запас", "quality":"Качество"}
        columns.update({"coverage_status":"","excess_status":"","expiry_status":"","quality_status":"","all_risks":""})
        st.caption(f"Показано {len(view)} из {len(result)} позиций. Обеспеченность, сроки и качество оцениваются отдельно; при плохих данных выводы условны. Для подробного графика откройте «Разбор позиции».")
        st.dataframe(display_table(view.reindex(columns=list(columns))), hide_index=True, use_container_width=True)
        st.subheader("Сводка по складам и категориям")
        st.dataframe(display_table(result.groupby(["warehouse","category","priority"]).size().rename("Позиций").reset_index()), hide_index=True, use_container_width=True)
        st.subheader("4. Сохраните результаты")
        st.caption("Русскоязычный отчёт для обсуждения и исходные данные для следующего расчёта.")
        st.download_button("⬇ Скачать отчёт Excel на русском", excel_bytes({"Результаты":display_table(result, round_values=False),"Остатки и расход":display_table(items, round_values=False),"Поставки и заявки":display_table(events, round_values=False),"Серии":display_table(lots, round_values=False),"Проверка прогноза":display_table(audit, round_values=False)}), "stockmed_report_ru.xlsx", type="primary")
        st.caption("Отчёт предназначен для просмотра. Для повторной загрузки используйте исходный шаблон с техническими полями.")
        st.download_button("⬇ Скачать данные для повторной загрузки", excel_bytes({"items":items,"events":events,"lots":lots}), "stockmed_input.xlsx")
    elif active == 1:
        st.subheader("Прогноз по выбранной позиции")
        if not paths:
            st.info("Нет позиций с достаточными данными.")
        else:
            names = {(r.item_id, r.warehouse): r.item_name for _, r in result.iterrows()}
            key = st.selectbox("Выберите препарат или материал и склад", list(paths), format_func=lambda k: f"{names.get(k, k[0])} — {k[1]} ({k[0]})")
            if mode == "Демонстрация":
                st.caption("Для выраженной сезонности выберите парацетамол, лоратадин или раствор для регидратации. Профили расхода условные.")
            r = result[(result.item_id == key[0]) & (result.warehouse == key[1])].iloc[0]
            st.subheader(r.item_name)
            st.caption(f"Склад: {key[1]} · Код позиции: {key[0]}")
            st.markdown(f"**{VALUES['priority'].get(r.priority, r.priority)}**")
            st.write(r.explanation)
            st.markdown(risk_cards_html(r), unsafe_allow_html=True)
            st.caption("Статусы оцениваются независимо. При недостаточных или устаревших данных выводы об обеспеченности условны.")
            if r.quality != "OK":
                st.warning(localize_message(r.quality))
            st.markdown(action_box_html(r.action), unsafe_allow_html=True)
            a,b,c = st.columns(3)
            a.metric("Остаток", f"{r.current_stock:.0f}")
            b.metric("Страховой запас", f"{r.safety_stock:.0f}")
            c.metric("Прогноз 3 мес.", f"{r.forecast_3m:.0f}")
            st.caption(f"Метод: {r.method}. Корректировка: {r.adjustment_pct:g}% — {r.adjustment_reason or 'нет'}. Единица: {r.base_unit}.")
            path = paths[key].copy()
            profile, profile_explanation = consumption_profile(histories.get(key, {}))
            with st.container(border=True):
                st.markdown(f"**Характер расхода: {profile}**")
                st.write(profile_explanation)
                st.caption("Описательная оценка исторических данных по условным порогам, а не новый метод прогноза. На демо профиль синтетический.")
            overdue = overdue_deliveries(events, key, as_of, r.pack_size)
            if not overdue.empty:
                st.warning("Есть просроченные подтверждённые поставки. Они исключены из прогноза до уточнения фактического поступления.", icon=":material/schedule:")
                st.dataframe(overdue, hide_index=True, use_container_width=True)
            st.plotly_chart(balance_figure(path, r.safety_stock, r.base_unit), use_container_width=True)
            st.caption("Бирюзовая линия — прогноз остатка на конец дня; пунктир — страховой запас. Красная область — дни с неудовлетворённой потребностью. Метки +количество показывают подтверждённые поступления в базовых единицах.")
            event_chart = events_figure(path, r.base_unit)
            if event_chart is None:
                st.subheader("Поставки, дефицит и истечение срока")
                st.info("По учтённым данным в прогнозируемом периоде нет подтверждённых поступлений, неудовлетворённой потребности и прогнозируемых потерь из-за истечения срока годности.", icon=":material/info:")
                if not overdue.empty:
                    st.caption("Просроченные поставки показаны отдельно выше и не включены в расчёт.")
            else:
                st.plotly_chart(event_chart, use_container_width=True)
            st.caption("Истечение срока на графике — не все серии с близким сроком годности, а количество, которое по модели останется неиспользованным к этому сроку. Сами сроки серий доступны в разделе «Серии и качество».")
            weekly = weekly_forecast(path)
            st.plotly_chart(weekly_figure(weekly, r.base_unit), use_container_width=True)
            st.caption("Каждый столбец — сумма прогнозируемой потребности за семь дней от даты расчёта. Последняя неделя может быть неполной; её длина указана при наведении. Прогноз не ограничивается имеющимся остатком.")
            path["week"] = [(d-as_of).days//7+1 for d in path.date]
            path["month"] = path.date.map(lambda d: d.strftime("%Y-%m"))
            agg = {"demand":"sum","received":"sum","unmet":"sum","expired":"sum","balance":"last"}
            st.write("Ближайшие четыре недели")
            st.dataframe(display_table(path[path.week.le(4)].groupby("week").agg(agg).reset_index()), hide_index=True, use_container_width=True)
            st.write("Прогноз на три месяца от даты расчёта (по календарным месяцам, крайние могут быть неполными)")
            st.dataframe(display_table(path.groupby("month").agg(agg).reset_index()), hide_index=True, use_container_width=True)
            h = pd.DataFrame([{"period":pd.Timestamp(d),"usage":v,"type":"Факт"} for d,v in histories.get(key,{}).items()],
                             columns=["period","usage","type"])
            # Compare like with like: monthly totals versus equivalent full-month
            # rates derived from the actual daily forecast, not partial-month sums.
            f = path.groupby("month").demand.mean().reset_index().rename(columns={"demand":"usage","month":"period"})
            f["period"] = pd.to_datetime(f.period)
            f["usage"] = f["usage"] * f["period"].dt.days_in_month
            f["type"] = "Прогноз (месячный темп)"
            chart = pd.concat([h,f],ignore_index=True).sort_values("period")
            chart["period_ru"] = chart.period.map(ru_month)
            forecast_fig = px.line(chart,x="period",y="usage",color="type",custom_data=["period_ru"],color_discrete_map={"Факт":"#7897a9","Прогноз (месячный темп)":"#176d83"},labels={"period":"Период","usage":"Расход за полный месяц","type":"Вид данных"},markers=True,title="История и сезонный прогноз расхода")
            forecast_fig.update_traces(hovertemplate="%{customdata[0]}<br>Расход: %{y:.2f}<extra>%{fullData.name}</extra>")
            forecast_fig.update_traces(selector=dict(name="Прогноз (месячный темп)"),line=dict(dash="dash",width=3))
            russian_axis(forecast_fig, chart.period, monthly=True)
            if not f.empty:
                forecast_fig.add_vline(x=f.period.iloc[0],line_dash="dot",line_color="#176d83")
            st.plotly_chart(forecast_fig,use_container_width=True)
            st.caption("Для сравнения сезонности прогноз показан в пересчёте на полный календарный месяц, включая крайние неполные месяцы. Фактический объём потребности ровно за три месяца от даты расчёта указан в таблице выше.")
            st.write("Подтверждённые поставки, возможности дозаказа и заявки")
            st.dataframe(pd.DataFrame([{"Подтверждено за 3 мес.":r.confirmed_3m,"Свободно по договору":r.contract_available,"Не подтверждено":r.planned,"Заявки":r.requests}]),hide_index=True)
            with st.expander(":material/tune: Что произойдёт при изменении условий?"):
                st.caption("Эксперимент: исходные данные не изменяются. Задержка сдвигает только будущие подтверждённые поставки этой позиции; просроченные остаются исключёнными.")
                growth = st.slider("Изменение потребности, %", -50, 100, 0, key="whatif_growth")
                delay = st.slider("Задержка подтверждённых поставок, дней", 0, 60, 0, key="whatif_delay")
                if st.button("Рассчитать сценарий", key="whatif_run", type="primary"):
                    try:
                        before, after, rb, ra = scenario_analysis(items, events, lots, key, as_of, growth, delay,
                            stale_days=stale, normal_safety=normal, critical_safety=critical, expiry_days=expiry, excess_days=excess)
                        comparison = pd.DataFrame({"Показатель":["Потребность за 3 месяца","Неудовлетворённая потребность","Дней с дефицитом","Остаток на конец периода","Дата первого дефицита"],
                            "Исходный расчёт":[f"{rb.forecast_3m:.2f}",f"{rb.unmet_qty:.2f}",str(rb.unmet_days),f"{before.balance.iloc[-1]:.2f}",str(rb.shortage_date or "нет")],
                            "Сценарий":[f"{ra.forecast_3m:.2f}",f"{ra.unmet_qty:.2f}",str(ra.unmet_days),f"{after.balance.iloc[-1]:.2f}",str(ra.shortage_date or "нет")]})
                        st.dataframe(comparison, hide_index=True)
                        st.plotly_chart(balance_figure(after, ra.safety_stock, ra.base_unit), use_container_width=True, key="whatif_chart")
                        st.caption("Результат гипотетический, не заявка на закупку. " + str(ra.quality))
                    except ValueError as exc:
                        st.warning(str(exc))
            with st.expander(":material/list_alt: Показать подробный расчёт по дням"):
                st.dataframe(display_table(path.drop(columns=["week","month"])),hide_index=True, use_container_width=True)
    elif active == 2:
        st.subheader("Сроки годности и качество данных")
        st.caption("Первая таблица показывает риски по позициям. Вторая — исходные серии и даты годности.")
        st.markdown("**Риски и актуальность сведений**")
        st.dataframe(display_table(result.reindex(columns=["item_id","item_name","warehouse","updated_at","expiring","expired_now","projected_expired","quality_status","history_coverage","history_months","missing_months","quality"])),hide_index=True, use_container_width=True)
        st.markdown("**Серии на складах**")
        st.dataframe(display_table(lots),hide_index=True, use_container_width=True)
        st.caption("FEFO: модель использует в первую очередь серии с ближайшим сроком. Неизвестные сроки будущих поставок не моделируются.")
    elif active == 3:
        st.subheader("Распределение средств")
        st.caption("Измените условный бюджет в настройках слева, чтобы сравнить варианты.")
        allocation = allocate_budget(result, budget)
        spent = allocation.allocated_cost.sum()
        b1, b2, b3 = st.columns(3)
        b1.metric("Доступный бюджет", f"{budget:,.0f} ₽")
        b2.metric("Распределено", f"{spent:,.0f} ₽")
        b3.metric("Остаток бюджета", f"{budget-spent:,.0f} ₽")
        st.dataframe(display_table(allocation),hide_index=True, use_container_width=True)
        st.caption("Ориентировочная закупка целыми упаковками. Приоритет: срочность, критичность, дата риска. Не создаёт заказов и не гарантирует устранения раннего разрыва. Свободные договорные объёмы требуют проверки.")
    elif active == 4:
        st.subheader("Насколько точен прогноз")
        st.caption("Ретроспективная проверка: прогноз на один месяц вперёд сравнивается с известным фактом.")
        if audit.empty:
            st.info("Недостаточно данных для оценки точности.")
        else:
            st.dataframe(display_table(audit),hide_index=True, use_container_width=True)
        st.caption("MAPE исключает месяцы с нулевым фактом; WAPE рассчитывается при ненулевой сумме факта. Результаты демо не доказывают точность на реальных данных.")
        st.subheader("Сравнение экспериментальных моделей")
        st.caption("Одинаковые проверочные месяцы, прогноз на месяц вперёд; фиксированные параметры. Результаты не заменяют текущую модель автоматически и не являются независимой оценкой выбранного победителя.")
        if histories:
            model_key = st.selectbox("Позиция для сравнения методов", list(histories), format_func=lambda k: f"{k[0]} — {k[1]}", key=f"model_position_{scope}")
            scores = compare_models(histories[model_key])
            if scores.empty:
                st.info("Для сопоставления методов требуется не менее 30 последовательных известных месяцев.")
            else:
                st.dataframe(scores.round(2), hide_index=True, use_container_width=True)
                st.caption("MAE — средняя абсолютная ошибка; WAPE — ошибка относительно суммарного расхода; MAPE исключает нулевые фактические месяцы.")
        st.subheader("Оценка предупреждений в пилоте")
        st.caption("Предварительная методика: одна строка — независимое полностью наблюдаемое окно по позиции и складу. Даты отсутствуют только когда события действительно не было; сигнал в день дефицита или позже считается поздним. Окончательные правила согласуются с заказчиком.")
        sample_log = pilot_demo(as_of)
        st.download_button("Скачать заполненный синтетический журнал (CSV)",csv_bytes(sample_log),"pilot_demo.csv")
        st.download_button("Скачать пустой шаблон журнала (CSV)",csv_bytes(pd.DataFrame(columns=PILOT_COLUMNS)),"pilot_log.csv",type="primary")
        log_mode = st.radio("Источник журнала", ["Синтетический пример","Загрузить CSV"], key="pilot_mode")
        log = sample_log if log_mode == "Синтетический пример" else None
        if log_mode == "Загрузить CSV":
            f = st.file_uploader("Журнал полностью наблюдаемых окон (CSV)", type=["csv"], key="pilot_upload")
            if f is not None:
                log = read_csv(f)
        if log is not None:
            try:
                metrics = pilot_metrics(log)
                st.dataframe(pd.DataFrame([{"Показатель":k,"Значение":round(v,2) if isinstance(v,(float,int)) else "Нет данных"} for k,v in metrics.items()]),hide_index=True)
                st.caption("Синтетический пример не является результатом пилота. Расчёт использует переданные даты; воспроизведение исторических снимков пока не автоматизировано.")
            except ValueError as exc:
                st.error(localize_message(str(exc)))
    elif active == 5:
        st.subheader("Данные, использованные в расчёте")
        st.caption("Здесь можно проверить исходные значения. Таблицы предназначены для просмотра, а не для складских операций.")
        st.markdown("**Остатки, расход и нормативы**")
        st.dataframe(display_table(items),hide_index=True, use_container_width=True)
        st.markdown("**Поставки и заявки**")
        st.dataframe(display_table(events),hide_index=True, use_container_width=True)
        st.markdown("**Серии и сроки годности**")
        st.dataframe(display_table(lots),hide_index=True, use_container_width=True)
        if st.button("Очистить текущий сеанс", help="Не заменяет согласованную политику удаления на сервере"):
            st.session_state.clear()
            st.rerun()
