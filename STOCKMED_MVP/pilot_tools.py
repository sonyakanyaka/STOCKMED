"""Experimental analysis helpers. Do not change the operational forecast automatically."""
from datetime import timedelta
import math
from statistics import mean
import pandas as pd
from inventory import analyze, baseline, day, number

METHODS = ("Среднее последних 3 месяцев", "Сезонное среднее", "Экспоненциальное сглаживание",
           "Хольт–Уинтерс (аддитивный)", "Кростон", "SBA", "TSB")


def experimental_prediction(history, target, method):
    v = list(history.values())
    if not v:
        return None
    if method == METHODS[0]:
        return mean(v[-3:])
    if method == METHODS[1]:
        same = [x for d,x in history.items() if d.month == target.month]
        return mean(same) if len(same)>=2 else None
    if method == METHODS[2]:
        level = v[0]
        for x in v[1:]:
            level = .3*x+.7*level
        return level
    if method == METHODS[3]:
        if len(v)<24:
            return None
        level = mean(v[:12])
        trend = (mean(v[12:24])-level)/12
        seasonal = [x-level for x in v[:12]]
        for i,x in enumerate(v[12:],12):
            idx = i%12
            prev = level
            level = .3*(x-seasonal[idx])+.7*(level+trend)
            trend = .1*(level-prev)+.9*trend
            seasonal[idx] = .2*(x-level)+.8*seasonal[idx]
        return max(0,level+trend+seasonal[len(v)%12])
    nonzero = [i for i,x in enumerate(v) if x>0]
    if not nonzero:
        return 0.
    first = nonzero[0]
    z = v[first]
    interval = first+1
    probability = 1/(first+1)
    elapsed = 0
    for x in v[first+1:]:
        elapsed += 1
        if x>0:
            z = .2*x+.8*z
            interval = .2*elapsed+.8*interval
            elapsed = 0
        probability = .2*int(x>0)+.8*probability
    if method == METHODS[4]:
        return z/interval
    if method == METHODS[5]:
        return .9*z/interval
    if method == METHODS[6]:
        return z*probability
    raise ValueError("Неизвестный метод")


def compare_models(hist):
    """Same rolling one-month test windows for all candidates, no future leakage.
    Fixed demonstration parameters; scores are exploratory, not holdout validation
    of a model selected using those same scores."""
    hist = dict(sorted(hist.items()))
    if len(hist)<30:
        return pd.DataFrame()
    expected = list(pd.date_range(min(hist),max(hist),freq="MS").date)
    if list(hist)!=expected:
        return pd.DataFrame()
    dates = list(hist)
    rows=[]
    for method in ("Текущая модель", *METHODS):
        predictions, facts = [], []
        for i in range(max(24,len(dates)-12),len(dates)):
            train = {d:hist[d] for d in dates[:i]}
            actual = hist[dates[i]]
            prediction = baseline(train, dates[i],0)[0] if method=="Текущая модель" else experimental_prediction(train,dates[i],method)
            if prediction is None:
                break
            predictions.append(prediction)
            facts.append(actual)
        if len(facts)!=len(dates)-max(24,len(dates)-12):
            continue
        errors = [abs(p-a) for p,a in zip(predictions,facts)]
        perc = [e/a*100 for e,a in zip(errors,facts) if a>0]
        rows.append({"Метод":method,"Проверено месяцев":len(facts),"MAE, ед.":mean(errors),
                     "WAPE, %":100*sum(errors)/sum(facts) if sum(facts)>0 else None,
                     "MAPE, %":mean(perc) if perc else None})
    return pd.DataFrame(rows)


def scenario_analysis(items, events, lots, key, as_of, growth, delay, **settings):
    """Hypothetical changes on a copy of one SKU/warehouse, not actual transactions."""
    def subset(frame):
        return frame.loc[(frame.item_id.astype(str).str.strip()==key[0]) &
                         (frame.warehouse.astype(str).str.strip()==key[1])].copy()
    i,e,l = map(subset,(items,events,lots))
    if len(i)!=1:
        raise ValueError("Выберите одну корректную позицию")
    if growth < -100 or growth > 100 or delay < 0 or delay > 90:
        raise ValueError("Параметры сценария вне диапазона")
    original, paths, _, _ = analyze(i,e,l,as_of,**settings)
    if key not in paths:
        raise ValueError("Исходный расчёт недоступен")
    before = paths[key]
    prior = i.iloc[0].get("adjustment_pct",0)
    prior = 0 if pd.isna(prior) or str(prior).strip()=="" else float(prior)
    pct = ((1+prior/100)*(1+growth/100)-1)*100
    i["adjustment_pct"] = pct
    i["adjustment_reason"] = "Гипотетический сценарий"
    for idx,row in e.iterrows():
        if row.status=="confirmed":
            d=day(row.delivery_date,"delivery_date")
            if d>=as_of:
                e.loc[idx,"delivery_date"]=(d+timedelta(days=int(delay))).isoformat()
    after_result, after_paths, _, _=analyze(i,e,l,as_of,**settings)
    if key not in after_paths:
        raise ValueError("Сценарий не рассчитан: "+str(after_result.iloc[0].quality))
    return before, after_paths[key], original.iloc[0], after_result.iloc[0]


PILOT_COLUMNS = ["case_id","item_id","warehouse","window_start","window_end","alert_date",
                 "actual_shortage_date","manual_minutes","stockmed_minutes"]


def pilot_metrics(frame):
    """Each row is a pre-agreed independent, fully observed evaluation window.
    A signal after actual shortage does not count as early detection.
    Blank alert/actual dates mean explicitly no event, not missing observations."""
    if frame.empty or not set(PILOT_COLUMNS).issubset(frame.columns):
        raise ValueError("Заполните журнал пилота по шаблону")
    if frame.case_id.isna().any() or frame.case_id.astype(str).str.strip().eq("").any() or frame.case_id.astype(str).str.strip().duplicated().any():
        raise ValueError("Код случая должен быть уникальным и заполненным")
    tp=fp=fn=tn=late=0
    leads=[]; manual=[]; auto=[]; windows={}
    for _,r in frame.iterrows():
        if any(pd.isna(r[c]) or not str(r[c]).strip() for c in ("item_id","warehouse")):
            raise ValueError("Не заполнены код позиции или склад")
        start,end=day(r.window_start,"window_start"),day(r.window_end,"window_end")
        if end<start:
            raise ValueError("Конец окна раньше начала")
        key=(str(r.item_id).strip(),str(r.warehouse).strip())
        for a,b in windows.get(key,[]):
            if start<=b and end>=a:
                raise ValueError("Окна одной позиции и склада пересекаются")
        windows.setdefault(key,[]).append((start,end))
        def opt(c):
            return None if pd.isna(r[c]) or str(r[c]).strip()=="" else day(r[c],c)
        alert,actual=opt("alert_date"),opt("actual_shortage_date")
        if any(not start<=d<=end for d in (alert,actual) if d is not None):
            raise ValueError("Дата события вне окна")
        if actual and alert and alert<actual:
            tp+=1; leads.append((actual-alert).days)
        elif actual:
            fn+=1
            if alert:
                late+=1
        elif alert:
            fp+=1
        else:
            tn+=1
        if pd.notna(r.manual_minutes) and pd.notna(r.stockmed_minutes) and str(r.manual_minutes).strip() and str(r.stockmed_minutes).strip():
            manual.append(number(r.manual_minutes,"manual_minutes"))
            auto.append(number(r.stockmed_minutes,"stockmed_minutes"))
    signals=tp+fp+late
    return {"Окон":len(frame),"Ранних подтверждённых сигналов":tp,"Пропущено или поздно":fn,
            "Поздних сигналов (из пропущенных)":late,"Ложных сигналов":fp,"Окон без событий и сигналов":tn,
            "Доля обнаруженных заранее, %":100*tp/(tp+fn) if tp+fn else None,
            "Доля своевременных среди сигналов, %":100*tp/signals if signals else None,
            "Доля ложных среди сигналов, %":100*fp/signals if signals else None,
            "Средняя заблаговременность, дн.":mean(leads) if leads else None,
            "Парных замеров времени":len(manual),
            "Экономия времени, %":100*(sum(manual)-sum(auto))/sum(manual) if sum(manual)>0 else None}


def pilot_demo(as_of):
    end=as_of
    start=end-timedelta(days=29)
    def dt(n): return (start+timedelta(days=n)).isoformat()
    return pd.DataFrame([
        ["P1","S001","Стационар",dt(0),dt(29),dt(4),dt(12),45,12],
        ["P2","S002","Стационар",dt(0),dt(29),"",dt(14),30,10],
        ["P3","S003","Паллиативная служба",dt(0),dt(29),dt(5),"",25,9],
        ["P4","S004","Паллиативная служба",dt(0),dt(29),"","",20,8],
        ["P5","S005","Стационар",dt(0),dt(29),dt(18),dt(15),30,11],
    ],columns=PILOT_COLUMNS)
