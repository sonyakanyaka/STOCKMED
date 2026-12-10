"""Explanatory charts for STOCKMED. All quantities come from the existing forecast."""
from datetime import timedelta
import math
from statistics import mean, pstdev

import pandas as pd
import plotly.express as px
from inventory import day, factor, number
from ui_labels import LABELS, display_table

MONTHS_RU = ("янв.", "фев.", "мар.", "апр.", "май", "июн.",
             "июл.", "авг.", "сен.", "окт.", "ноя.", "дек.")


def ru_date(value, year=True):
    d = pd.Timestamp(value)
    return f"{d.day} {MONTHS_RU[d.month-1]}" + (f" {d.year}" if year else "")


def ru_month(value):
    d = pd.Timestamp(value)
    return f"{MONTHS_RU[d.month-1]} {d.year}"


def russian_axis(fig, values, monthly=False, max_ticks=9):
    """Explicit Russian tick labels; works without loading a browser locale."""
    dates = sorted({pd.Timestamp(d) for d in values})
    if not dates:
        return fig
    stride = max(1, math.ceil((len(dates)-1)/max(1,max_ticks-1)))
    ticks = dates[::stride]
    if ticks[-1] != dates[-1] and len(ticks) < max_ticks+1:
        ticks.append(dates[-1])
    fig.update_xaxes(tickmode="array", tickvals=ticks,
                     ticktext=[ru_month(d) if monthly else ru_date(d) for d in ticks],
                     tickangle=-25 if monthly else 0)
    return fig


def shortage_intervals(path):
    """Inclusive runs of days with unmet demand (not merely zero closing stock)."""
    dates = sorted({pd.Timestamp(d).date() for d in path.loc[path.unmet > 1e-7, "date"]})
    runs = []
    for d in dates:
        if runs and d == runs[-1][1] + timedelta(days=1):
            runs[-1] = (runs[-1][0], d)
        else:
            runs.append((d,d))
    return runs


def overdue_deliveries(events, key, as_of, pack_size):
    """Confirmed past-due events excluded by inventory.analyze; base quantities."""
    records = []
    for _, e in events.iterrows():
        if (str(e.item_id).strip(), str(e.warehouse).strip()) != key or e.status != "confirmed":
            continue
        d = day(e.delivery_date, "delivery_date")
        if d < as_of:
            records.append({"Код события": str(e.event_id), "Плановая дата": d.strftime("%d.%m.%Y"),
                            "Количество в базовых единицах": number(e.quantity,"quantity")*factor(e.quantity_unit,pack_size),
                            "Просрочка, дн.": (as_of-d).days,
                            "Учёт в прогнозе": "Исключена — уточнить статус"})
    return pd.DataFrame(records, columns=["Код события","Плановая дата","Количество в базовых единицах",
                                           "Просрочка, дн.","Учёт в прогнозе"])


def consumption_profile(hist):
    """Descriptive heuristic, not a clinical classification or proof of seasonality."""
    if len(hist) < 12:
        return "Недостаточно истории", "Для характеристики расхода нужно не менее 12 известных месяцев."
    values = list(hist.values())
    avg = mean(values)
    if avg <= 0:
        return "Нулевой расход", "В известных месяцах расход равен нулю; уточните реальную потребность."
    cv = pstdev(values)/avg
    zero_share = sum(v == 0 for v in values)/len(values)
    if zero_share >= .20:
        return "Нерегулярный расход", f"Месяцы без расхода: {zero_share:.0%}. Возможны отдельные всплески."
    # Compare month-of-year averages across years; require repeated observations
    # for all 12 months and positive year-to-year correlation at lag 12.
    groups = {m:[v for d,v in hist.items() if d.month == m] for m in range(1,13)}
    pairs = [(v,hist[d.replace(year=d.year-1)]) for d,v in hist.items()
             if d.year > 1 and d.replace(year=d.year-1) in hist]
    if all(len(v)>=2 for v in groups.values()) and len(pairs)>=12:
        monthly = [mean(groups[m]) for m in range(1,13)]
        a,b = zip(*pairs)
        corr = pd.Series(a,dtype=float).corr(pd.Series(b,dtype=float)) if pstdev(a)>0 and pstdev(b)>0 else 0
        if pstdev(monthly)/avg >= .15 and pd.notna(corr) and corr >= .55:
            peak = MONTHS_RU[monthly.index(max(monthly))]
            return "Выраженная сезонность", f"Повторяющийся годовой профиль; исторический максимум — {peak} Коэффициент повторяемости через 12 месяцев: {corr:.2f}."
    if cv <= .20:
        return "Относительно стабильный расход", f"Исторический коэффициент вариации: {cv:.0%}; сильные колебания не выявлены."
    return "Изменчивый расход", f"Исторический коэффициент вариации: {cv:.0%}; устойчивая сезонность не подтверждена."


def weekly_forecast(path):
    """Seven-day windows from calculation date; the final week may be partial."""
    frame = path.copy()
    start = pd.Timestamp(frame.date.iloc[0]).date()
    frame["week"] = [(pd.Timestamp(d).date()-start).days//7+1 for d in frame.date]
    result = frame.groupby("week",sort=True).agg(
        start=("date","first"), end=("date","last"), days=("date","size"),
        demand=("demand","sum"), received=("received","sum"), unmet=("unmet","sum"),
        expired=("expired","sum"), balance=("balance","last")).reset_index()
    result["label"] = [f"{ru_date(a,False)} – {ru_date(b,False)}" for a,b in zip(result.start,result.end)]
    return result


def balance_figure(path, safety_stock, unit):
    frame = path.copy()
    frame["date_ru"] = frame.date.map(ru_date)
    fig = px.line(frame,x="date",y="balance",custom_data=["date_ru"],
                  labels={"date":"Дата","balance":f"Остаток на конец дня, {unit}"},
                  title="Ежедневный прогноз остатка")
    fig.update_traces(line=dict(color="#176d83",width=3),
                      hovertemplate="%{customdata[0]}<br>Остаток: %{y:.2f}<extra></extra>")
    fig.update_layout(paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)",
                      margin=dict(l=20,r=20,t=85,b=20),hovermode="closest")
    fig.add_hline(y=safety_stock,line_dash="dash",line_color="#b7812e",annotation_text="Страховой запас")
    for start,end in shortage_intervals(frame):
        fig.add_vrect(x0=pd.Timestamp(start)-pd.Timedelta(hours=12),
                      x1=pd.Timestamp(end)+pd.Timedelta(hours=12),
                      fillcolor="#bb4148",opacity=.14,line_width=0,layer="below")
    for i,(_, row) in enumerate(frame.loc[frame.received>1e-7].iterrows()):
        dt = pd.Timestamp(row.date)
        fig.add_vline(x=dt,line_dash="dot",line_color="#288b83")
        fig.add_annotation(x=dt,y=1,yref="paper",text=f"+{row.received:g} · {ru_date(dt,False)}",
                           showarrow=False,yshift=10+18*(i%2),font=dict(color="#176d83",size=11),
                           bgcolor="rgba(255,255,255,.92)")
    return russian_axis(fig,frame.date)


def events_figure(path, unit):
    event_cols = ["received","unmet","expired"]
    if not (path[event_cols]>1e-7).any().any():
        return None
    frame = display_table(path[["date",*event_cols]],round_values=False)
    frame["Дата (рус.)"] = frame[LABELS["date"]].map(ru_date)
    fig = px.bar(frame,x=LABELS["date"],y=[LABELS[k] for k in event_cols],
                 custom_data=["Дата (рус.)"],barmode="group",
                 color_discrete_sequence=["#288b83","#bb4148","#c68b28"],
                 labels={"variable":"Показатель","value":f"Количество, {unit}"},
                 title="Поставки, дефицит и истечение срока")
    fig.update_traces(hovertemplate="%{customdata[0]}<br>%{y:.2f}<extra>%{fullData.name}</extra>")
    return russian_axis(fig,path.date)


def weekly_figure(weekly, unit):
    fig = px.bar(weekly,x="label",y="demand",custom_data=["days"],
                 labels={"label":"Неделя от даты расчёта","demand":f"Потребность, {unit}"},
                 title="Прогноз потребности по неделям",color_discrete_sequence=["#176d83"])
    fig.update_traces(hovertemplate="%{x}<br>Потребность: %{y:.2f}<br>Дней: %{customdata[0]}<extra></extra>")
    fig.update_xaxes(type="category",tickangle=-30)
    return fig
