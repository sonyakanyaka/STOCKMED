from datetime import date
from io import BytesIO

import pandas as pd
import plotly.express as px
import streamlit as st

from inventory import (ITEMS, EVENTS, LOTS, WAREHOUSES, CATEGORIES, PRIORITIES,
                       analyze, allocate_budget, demo)

from ui_labels import LABELS, VALUES, display_table, localize_message

st.set_page_config(page_title="СТОКМЕД | MVP 0.2", page_icon="📦", layout="wide")
st.title("📦 СТОКМЕД")
st.caption("Помощник фармацевта и закупочной службы · MVP 0.2")
st.markdown("Загрузите данные о запасах, проверьте предупреждения и скачайте отчёт для принятия решения.")
st.warning("Демонстрационная версия. Используйте только синтетические данные на публичном сайте. Решение принимает фармацевт и закупочная служба. Для реального пилота необходима согласованная защищённая площадка.")
with st.sidebar:
    st.header("⚙️ Настройки расчёта")
    st.caption("Меняйте параметры — прогноз обновляется автоматически.")
    as_of = st.date_input("Дата расчёта", date.today())
    stale = st.number_input("Допустимый возраст выгрузки, дней", 0, 90, 7)
    normal = st.number_input("Страховой период обычных позиций, дней", 0, 90, 7, help="Дополнительный запас на случай колебаний расхода.")
    critical = st.number_input("Страховой период критичных позиций, дней", 0, 90, 14, help="Задаётся отдельно для наиболее важных позиций.")
    expiry = st.number_input("Предупреждать об истечении срока за, дней", 1, 365, 60)
    excess = st.number_input("Горизонт избыточного запаса, дней", 1, 365, 90)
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

sample = demo(as_of)
st.subheader("1. Выберите источник данных")
mode = st.radio("Источник данных", ["Демонстрация", "Excel", "CSV"], horizontal=True,
                format_func=lambda value: {"Демонстрация": "🧪 Демо-данные", "Excel": "📄 Загрузить Excel", "CSV": "📁 Загрузить CSV"}[value])
with st.expander("📥 Скачать шаблоны и посмотреть правила загрузки", expanded=False):
    st.download_button("⬇ Скачать Excel-шаблон (3 листа)", excel_bytes(dict(zip(("items", "events", "lots"), sample))), "stockmed_v02.xlsx", type="primary")
    for file_key, frame, title in zip(("items", "events", "lots"), sample, ("Остатки и расход", "Поставки и заявки", "Серии и сроки годности")):
        st.download_button(f"⬇ {title} (CSV)", csv_bytes(frame), file_key+".csv")
    st.caption("В шаблонах сохранены технические названия полей для корректного импорта. Не переименовывайте их.")
    st.markdown("**items** — одна строка на код и склад; **events** — отдельные поставки и заявки; **lots** — серии текущего остатка. quantity_unit: base (единицы) или pack (упаковки). unit_price — цена базовой единицы. contract_available — только свободный объём договора, не заказанный ранее. additional_requests — отдельные заявки, не продублированные в events. История usage_ГГГГ_ММ — только завершённые месяцы. confirmed — подтверждено; planned — запланировано, но не подтверждено; requested — заявка; cancelled — отменено. Для отсутствующих поставок или серий используйте лист с заголовками без строк.")
try:
    if mode == "Демонстрация":
        items, events, lots = sample
        st.info("Синтетический пример: один препарат на двух складах, подтверждённая поставка позже исчерпания остатка.")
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
    with st.expander("✏️ Изменить прогноз и нормативы (необязательно)"):
        st.caption("Редактируйте только доступные ячейки. Изменения пересчитывают прогноз, но не изменяют исходный файл. При поправке потребности укажите причину.")
        for col in ("adjustment_pct", "adjustment_reason", "min_stock", "safety_days"):
            if col not in items:
                items[col] = None
        edit_cols = ["item_id", "item_name", "warehouse", "adjustment_pct", "adjustment_reason", "min_stock", "safety_days"]
        if not set(edit_cols).issubset(items.columns):
            raise ValueError("Новый формат требует кода позиции и склада. Старые файлы необходимо дополнить, не подставляя вымышленные даты.")
        edited = st.data_editor(items[edit_cols], disabled=edit_cols[:3], hide_index=True,
                                column_config={"item_id": "Код позиции", "item_name": "Наименование", "warehouse": "Склад",
                                               "adjustment_pct": st.column_config.NumberColumn("Поправка, %", min_value=-100, max_value=1000),
                                               "adjustment_reason": st.column_config.TextColumn("Причина корректировки"),
                                               "min_stock": st.column_config.NumberColumn("Минимум", min_value=0),
                                               "safety_days": st.column_config.NumberColumn("Буфер, дней", min_value=0, max_value=180)},
                                key="adjustments")
        items = items.copy()
        for col in edit_cols[3:]:
            items[col] = edited[col].values
    result, paths, histories, audit = analyze(items, events, lots, as_of, stale, normal, critical, expiry, excess)
except Exception as exc:
    st.error(f"Ошибка данных: {localize_message(str(exc))}")
    st.stop()

st.success("Расчёт выполнен. Выберите раздел ниже, чтобы изучить результаты.")
st.subheader("2. Результаты расчёта")
a,b,c,d = st.columns(4)
a.metric("Позиций по складам", len(result))
b.metric("🔴 Срочно", int(result.priority.eq("Красный").sum()))
c.metric("🟡 Внимание", int(result.priority.eq("Жёлтый").sum()))
d.metric("⚪ Требуют проверки", int(result.quality.ne("OK").sum()))
st.caption("Количество строк — пары код + склад, а не число уникальных препаратов. Разные единицы измерения не суммируются.")
st.caption("Нажмите на название раздела, чтобы открыть его.")
tabs = st.tabs(["📊 Панель руководителя", "🔎 Разбор позиции", "📅 Серии и качество", "💰 Бюджет", "📈 Проверка прогноза", "📂 Исходные данные"])
with tabs[0]:
    st.subheader("Что требует внимания")
    st.caption("🔴 Срочно  ·  🟡 Внимание  ·  🟢 Риски не выявлены  ·  ⚪ Проверить данные")
    st.markdown("**Фильтры списка**")
    f1, f2, f3 = st.columns(3)
    wh = f1.multiselect("Склад", list(WAREHOUSES), default=list(WAREHOUSES))
    cat = f2.multiselect("Категория", list(CATEGORIES), default=list(CATEGORIES))
    priorities = f3.multiselect("Приоритет", PRIORITIES, default=PRIORITIES, format_func=lambda p: VALUES["priority"].get(p, p))
    view = result[result.warehouse.isin(wh) & result.category.isin(cat) & result.priority.isin(priorities)]
    columns = {"priority":"Приоритет", "item_name":"Позиция", "warehouse":"Склад", "explanation":"Почему", "action":"Действие", "current_stock":"Остаток", "shortage_date":"Первый дефицит", "next_delivery":"Ближайшая поставка", "gap_days":"Дней до следующей поставки", "safety_stock":"Страховой запас", "quality":"Качество"}
    st.caption(f"Показано {len(view)} из {len(result)} позиций. Для подробного графика откройте «Разбор позиции».")
    st.dataframe(display_table(view.reindex(columns=list(columns))), hide_index=True, use_container_width=True)
    st.subheader("Сводка по складам и категориям")
    st.dataframe(display_table(result.groupby(["warehouse","category","priority"]).size().rename("Позиций").reset_index()), hide_index=True, use_container_width=True)
    st.subheader("3. Сохраните результаты")
    st.download_button("⬇ Скачать отчёт Excel на русском", excel_bytes({"Результаты":display_table(result, round_values=False),"Остатки и расход":display_table(items, round_values=False),"Поставки и заявки":display_table(events, round_values=False),"Серии":display_table(lots, round_values=False),"Проверка прогноза":display_table(audit, round_values=False)}), "stockmed_report_ru.xlsx", type="primary")
    st.caption("Отчёт предназначен для просмотра. Для повторной загрузки используйте исходный шаблон с техническими полями.")
    st.download_button("⬇ Скачать данные для повторной загрузки", excel_bytes({"items":items,"events":events,"lots":lots}), "stockmed_input.xlsx")
with tabs[1]:
    st.subheader("Прогноз по выбранной позиции")
    if not paths:
        st.info("Нет позиций с достаточными данными.")
    else:
        names = {(r.item_id, r.warehouse): r.item_name for _, r in result.iterrows()}
        key = st.selectbox("Выберите препарат или материал и склад", list(paths), format_func=lambda k: f"{names.get(k, k[0])} — {k[1]} ({k[0]})")
        r = result[(result.item_id == key[0]) & (result.warehouse == key[1])].iloc[0]
        st.subheader(r.item_name)
        st.markdown(f"**{VALUES['priority'].get(r.priority, r.priority)}**")
        st.write(r.explanation)
        st.markdown("**Что делать:**")
        st.write(r.action)
        a,b,c = st.columns(3)
        a.metric("Остаток", f"{r.current_stock:.0f}")
        b.metric("Страховой запас", f"{r.safety_stock:.0f}")
        c.metric("Прогноз 3 мес.", f"{r.forecast_3m:.0f}")
        st.caption(f"Метод: {r.method}. Корректировка: {r.adjustment_pct:g}% — {r.adjustment_reason or 'нет'}. Единица: {r.base_unit}.")
        path = paths[key].copy()
        fig = px.line(path, x="date", y="balance", labels={"date":"Дата","balance":"Остаток на конец дня"}, title="Ежедневный прогноз остатка")
        fig.add_hline(y=r.safety_stock, line_dash="dash", annotation_text="Страховой запас")
        for dt in path.loc[path.received.gt(0),"date"]:
            fig.add_shape(type="line", x0=str(dt), x1=str(dt), y0=0, y1=1, yref="paper", line=dict(dash="dot", color="green"))
        st.plotly_chart(fig, use_container_width=True)
        st.plotly_chart(px.bar(display_table(path, round_values=False), x=LABELS["date"], y=[LABELS[k] for k in ("received","unmet","expired")], barmode="group", labels={"variable":"Показатель","value":"Количество"}, title="Поставки, дефицит и истечение срока"), use_container_width=True)
        path["week"] = [(d-as_of).days//7+1 for d in path.date]
        path["month"] = path.date.map(lambda d: d.strftime("%Y-%m"))
        agg = {"demand":"sum","received":"sum","unmet":"sum","expired":"sum","balance":"last"}
        st.write("Ближайшие четыре недели")
        st.dataframe(display_table(path[path.week.le(4)].groupby("week").agg(agg).reset_index()), hide_index=True, use_container_width=True)
        st.write("Прогноз на три месяца от даты расчёта (по календарным месяцам, крайние могут быть неполными)")
        st.dataframe(display_table(path.groupby("month").agg(agg).reset_index()), hide_index=True, use_container_width=True)
        h = pd.DataFrame([{"period":d,"usage":v,"type":"Факт"} for d,v in histories.get(key,{}).items()])
        f = path.groupby("month").demand.sum().reset_index().rename(columns={"demand":"usage","month":"period"})
        f["period"] = pd.to_datetime(f.period)
        f["type"] = "Прогноз (частичные месяцы возможны)"
        chart = pd.concat([h,f],ignore_index=True)
        st.plotly_chart(px.line(chart,x="period",y="usage",color="type",labels={"period":"Период","usage":"Расход","type":"Вид данных"},markers=True,title="История и прогноз расхода"),use_container_width=True)
        st.write("Подтверждённые поставки, возможности дозаказа и заявки")
        st.dataframe(pd.DataFrame([{"Подтверждено за 3 мес.":r.confirmed_3m,"Свободно по договору":r.contract_available,"Не подтверждено":r.planned,"Заявки":r.requests}]),hide_index=True)
        with st.expander("📋 Показать подробный расчёт по дням"):
            st.dataframe(display_table(path.drop(columns=["week","month"])),hide_index=True, use_container_width=True)
with tabs[2]:
    st.subheader("Сроки годности и качество данных")
    st.caption("Первая таблица показывает риски по позициям. Вторая — исходные серии и даты годности.")
    st.markdown("**Риски и актуальность сведений**")
    st.dataframe(display_table(result.reindex(columns=["item_id","item_name","warehouse","updated_at","expiring","expired_now","projected_expired","quality"])),hide_index=True, use_container_width=True)
    st.markdown("**Серии на складах**")
    st.dataframe(display_table(lots),hide_index=True, use_container_width=True)
    st.caption("FEFO: модель использует в первую очередь серии с ближайшим сроком. Неизвестные сроки будущих поставок не моделируются.")
with tabs[3]:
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
with tabs[4]:
    st.subheader("Насколько точен прогноз")
    st.caption("Ретроспективная проверка: прогноз на один месяц вперёд сравнивается с известным фактом.")
    if audit.empty:
        st.info("Недостаточно данных для оценки точности.")
    else:
        st.dataframe(display_table(audit),hide_index=True, use_container_width=True)
    st.caption("MAPE исключает месяцы с нулевым фактом; WAPE рассчитывается при ненулевой сумме факта. Результаты демо не доказывают точность на реальных данных.")
    st.write("Для оценки сигналов нужны датированные исторические снимки запасов и поставок, а также фактические случаи дефицита. Метрики раннего предупреждения, пропусков и ложных сигналов пока не рассчитаны.")
    template = pd.DataFrame(columns=["item_id","warehouse","snapshot_date","alert_date","actual_shortage_date","alert_confirmed","manual_minutes","stockmed_minutes"])
    st.download_button("⬇ Скачать шаблон журнала пилота (CSV)",csv_bytes(display_table(template)),"pilot_log.csv",type="primary")
with tabs[5]:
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
