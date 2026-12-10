"""Reproducible, entirely synthetic scenarios; no patient or customer data."""
from datetime import timedelta
import calendar
import math
import random
import pandas as pd
from inventory import ITEMS, EVENTS, LOTS, WAREHOUSES, CATEGORIES, baseline

SCENARIOS = {
    "mixed": ("Смешанный сценарий", "Дефицит до поставки, сезонность, излишки и разные статусы поставок."),
    "stable": ("Стабильное снабжение", "Запас и подтверждённые поступления покрывают прогнозный расход."),
    "shortage": ("Дефицит и задержки", "Низкие остатки, поздние и частичные поставки, ограниченные договоры."),
    "expiry": ("Излишки и сроки годности", "Избыточные запасы, несколько серий, просроченные остатки."),
    "quality": ("Качество данных", "Устаревшие выгрузки, пропуски истории, просроченные поставки и неполные серии."),
}
CATALOG = [
    ("Парацетамол, таблетки", "табл.", 10, 420, 4, "winter"),
    ("Ибупрофен, суспензия", "фл.", 1, 150, 180, "winter"),
    ("Натрия хлорид, раствор", "фл.", 10, 570, 45, "winter"),
    ("Раствор Рингера", "фл.", 10, 240, 65, "steady"),
    ("Глюкоза, раствор", "фл.", 10, 200, 39, "steady"),
    ("Омепразол, капсулы", "капс.", 14, 280, 9, "steady"),
    ("Лоратадин, таблетки", "табл.", 10, 180, 7, "spring"),
    ("Цетиризин, капли", "фл.", 1, 95, 160, "spring"),
    ("Сальбутамол, ингалятор", "шт.", 1, 75, 230, "winter"),
    ("Будесонид, суспензия", "конт.", 20, 260, 55, "winter"),
    ("Смектит, порошок", "пак.", 10, 160, 25, "summer"),
    ("Раствор для регидратации", "пак.", 10, 200, 30, "summer"),
    ("Лактулоза, сироп", "фл.", 1, 95, 250, "steady"),
    ("Панкреатин, таблетки", "табл.", 20, 240, 6, "steady"),
    ("Ондансетрон, раствор", "амп.", 5, 65, 75, "sporadic"),
    ("Метоклопрамид, раствор", "амп.", 10, 80, 16, "sporadic"),
    ("Дексаметазон, раствор", "амп.", 10, 110, 22, "sporadic"),
    ("Хлоргексидин, раствор", "фл.", 1, 140, 38, "steady"),
    ("Перекись водорода, раствор", "фл.", 1, 100, 25, "steady"),
    ("Декспантенол, крем", "туб.", 1, 55, 190, "summer"),
    ("Перчатки нитриловые, M", "шт.", 100, 2200, 7, "winter"),
    ("Перчатки нитриловые, S", "шт.", 100, 1500, 7, "winter"),
    ("Маски медицинские", "шт.", 50, 1800, 4, "winter"),
    ("Шприцы 5 мл", "шт.", 100, 750, 8, "steady"),
    ("Шприцы 10 мл", "шт.", 100, 550, 12, "steady"),
    ("Системы инфузионные", "шт.", 25, 300, 45, "steady"),
    ("Катетеры периферические", "шт.", 20, 170, 80, "sporadic"),
    ("Салфетки стерильные", "уп.", 10, 360, 28, "steady"),
    ("Повязки стерильные", "шт.", 10, 150, 95, "steady"),
    ("Контейнеры для биоматериала", "шт.", 50, 200, 15, "steady"),
]

def seasonal_factor(profile, month):
    # Explicit synthetic patterns, not epidemiological estimates.
    curves = {
        "winter": (1.65,1.42,1.12,.80,.62,.48,.43,.48,.72,1.02,1.30,1.58),
        "spring": (.55,.62,.88,1.40,1.75,1.48,1.12,.95,.77,.62,.52,.52),
        "summer": (.55,.58,.68,.82,1.12,1.43,1.65,1.54,1.15,.84,.64,.59),
        "steady": (.98,1.02,.96,1.03,1.00,.97,1.04,.98,1.02,1.01,.99,1.00),
        "sporadic": (1,)*12,
    }
    return curves[profile][month-1]

def make_scenario(as_of, scenario="mixed"):
    if scenario not in SCENARIOS:
        raise ValueError("Неизвестный сценарий")
    past = [(pd.Timestamp(as_of.replace(day=1))-pd.DateOffset(months=i)).date()
            for i in range(36,0,-1)]
    end = (pd.Timestamp(as_of)+pd.DateOffset(months=3)).date()
    rows, events, lots = [], [], []
    for i, (name, unit, pack, avg, price, profile) in enumerate(CATALOG):
        sku = f"S{i+1:03d}"
        for w, wh in enumerate(WAREHOUSES):
            rng = random.Random(20261210 + i*101 + w*10007)
            base = avg * (1 if w == 0 else .58)
            hist = {}
            for j,d in enumerate(past):
                v = base * seasonal_factor(profile,d.month) * (.90+.006*j) * rng.uniform(.91,1.09)
                if profile == "sporadic":
                    v *= rng.choice([0, .35, .9, 2.4])
                hist[d] = round(v)
            # Derive stock coverage from the same transparent forecast as the MVP.
            rates = []
            for n in range((end-as_of).days):
                d = as_of+timedelta(days=n)
                rates.append(baseline(hist,d,base)[0]/calendar.monthrange(d.year,d.month)[1])
            daily = max(sum(rates[:28])/28, .01)
            total = sum(rates)
            kind = (["gap","stable","expiry","buffer","quality","stable"][ (i+w*2)%6 ]
                    if scenario == "mixed" else scenario)
            critical = "высокая" if i%5==0 or kind in ("gap","shortage") else "обычная"
            lead = 12+i%15
            stock = math.ceil(total+daily*20)
            contract = 0
            req = 0
            event_no = 0
            def event(status, offset, qty):
                nonlocal event_no
                event_no += 1
                events.append([sku,wh,f"E{event_no:02d}",status,
                               "" if offset is None else (as_of+timedelta(days=offset)).isoformat(),
                               max(1,math.ceil(qty)),"base"])
            updated = as_of
            if kind in ("gap","shortage"):
                stock = max(1,math.floor(sum(rates[:(6+i%5)])))
                contract = math.ceil(daily*15)
                event("confirmed",18+i%8,daily*22)
                event("planned",4,daily*12)
                if i%2==0:
                    event("confirmed",45,daily*14)
                event("requested",None,daily*4)
                req = math.ceil(daily*2)
            elif kind == "stable":
                # Adequate stock with scheduled replenishment for some items.
                if i%2==0:
                    stock = math.ceil(sum(rates[:35])+daily*15)
                    event("confirmed",25,total+daily*20-stock)
                else:
                    stock = math.ceil(total+daily*20)
            elif kind == "expiry":
                stock = math.ceil(total*2.7+daily*30)
            elif kind == "buffer":
                stock = math.ceil(total+daily*2)
            elif kind == "quality":
                updated = as_of-timedelta(days=20) if i%3==0 else as_of
                if i%3==1:
                    event("confirmed",-4,daily*15)
                if i%3==2:
                    hist = dict(list(hist.items())[-2:])
            row = dict(zip(ITEMS,[sku,name+" (демо)",wh,CATEGORIES[0 if i<20 else 1],
                unit,"base",pack,stock,round(base,2),price,lead,contract,req,critical,updated.isoformat()]))
            row.update({f"usage_{d:%Y_%m}":hist.get(d) for d in past})
            rows.append(row)
            near = math.floor(stock*.7) if kind=="expiry" else math.floor(stock*.35)
            far = stock-near
            near_days = (-3 if i%4==0 else 12+i%13) if kind=="expiry" else 240
            if near:
                lots.append([sku,wh,"L01",(as_of+timedelta(days=near_days)).isoformat(),near,"base"])
            if far:
                qty = math.floor(far*.7) if kind=="quality" and i%3==2 else far
                if qty:
                    lots.append([sku,wh,"L02",(as_of+timedelta(days=480)).isoformat(),qty,"base"])
    return pd.DataFrame(rows),pd.DataFrame(events,columns=EVENTS),pd.DataFrame(lots,columns=LOTS)
