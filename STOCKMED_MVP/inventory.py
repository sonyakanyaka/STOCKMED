"""STOCKMED v0.2: transparent inventory planning, not an ordering system."""
from __future__ import annotations

import calendar
import math
import re
from datetime import date, timedelta
from statistics import mean, pstdev

import pandas as pd

WAREHOUSES = ("Стационар", "Паллиативная служба")
CATEGORIES = ("Лекарства", "Расходные материалы")
ITEMS = ["item_id", "item_name", "warehouse", "category", "base_unit",
         "quantity_unit", "pack_size", "current_stock", "avg_monthly_usage",
         "unit_price", "lead_time_days", "contract_available", "additional_requests",
         "criticality", "updated_at"]
EVENTS = ["item_id", "warehouse", "event_id", "status", "delivery_date",
          "quantity", "quantity_unit"]
LOTS = ["item_id", "warehouse", "lot_id", "expiry_date", "quantity", "quantity_unit"]
OPTIONAL = ["min_stock", "safety_days", "adjustment_pct", "adjustment_reason"]
STATUS = {"confirmed", "planned", "requested", "cancelled"}
PRIORITIES = ["Красный", "Жёлтый", "Серый", "Зелёный"]


def number(value, field, minimum=0):
    try:
        n = float(str(value).replace(",", "."))
    except (ValueError, TypeError):
        raise ValueError(f"{field}: требуется число")
    if not math.isfinite(n) or n < minimum:
        raise ValueError(f"{field}: недопустимое значение")
    return n


def required_text(value, field):
    if pd.isna(value) or not str(value).strip():
        raise ValueError(f"{field}: пустое значение")
    return str(value).strip()


def day(value, field):
    if pd.isna(value) or isinstance(value, (int, float)):
        raise ValueError(f"{field}: требуется дата YYYY-MM-DD")
    try:
        parsed = pd.Timestamp(value)
        if pd.isna(parsed):
            raise ValueError
        return parsed.date()
    except (ValueError, TypeError, OverflowError):
        raise ValueError(f"{field}: неверная дата")


def optional(row, field, default):
    v = row.get(field, default)
    return default if pd.isna(v) or str(v).strip() == "" else v


def factor(unit, pack_size):
    if unit == "base":
        return 1
    if unit == "pack":
        return pack_size
    raise ValueError("quantity_unit: допустимо base или pack")


def normalize(df, required):
    df = df.copy()
    df.columns = [str(c).strip().lstrip("\ufeff") for c in df.columns]
    if df.columns.duplicated().any():
        raise ValueError("Повторяющиеся столбцы")
    missing = set(required) - set(df.columns)
    if missing:
        raise ValueError("Нет столбцов: " + ", ".join(sorted(missing)))
    return df


def history(row, columns, as_of, multiplier):
    result = {}
    for c in columns:
        if not c.startswith("usage_"):
            continue
        if not re.fullmatch(r"usage_\d{4}_\d{2}", c):
            raise ValueError(f"Неверный столбец истории: {c}")
        y, m = map(int, c.split("_")[1:])
        period = date(y, m, 1)
        if pd.isna(row[c]) or str(row[c]).strip() == "":
            continue
        if period >= as_of.replace(day=1):
            raise ValueError(f"{c}: используйте только завершённые месяцы")
        result[period] = number(row[c], c) * multiplier
    return dict(sorted(result.items()))


def baseline(hist, target, avg):
    same = [v for d, v in hist.items() if d.month == target.month]
    if len(same) >= 2:
        return mean(same), "среднее за одноимённые месяцы"
    recent = list(hist.values())[-3:]
    if recent:
        return mean(recent), "среднее последних доступных месяцев (до 3)"
    return avg, "введённый среднемесячный расход"


def backtest(hist):
    """Rolling-origin monthly demand evaluation; no future leakage."""
    errors, actuals, percentages = [], [], []
    dates = list(hist)
    for i, d in enumerate(dates):
        if i < 3:
            continue
        train = {k: hist[k] for k in dates[:i]}
        pred, _ = baseline(train, d, 0)
        actual = hist[d]
        errors.append(abs(pred - actual))
        actuals.append(actual)
        if actual > 0:
            percentages.append(abs(pred - actual) / actual * 100)
    return {"periods": len(errors), "wape": 100 * sum(errors) / sum(actuals) if sum(actuals) else None,
            "mape": mean(percentages) if percentages else None, "mape_periods": len(percentages)}


def simulate(as_of, rates, opening_lots, arrivals):
    """Expiry valid through printed date; arrival at start of day; FEFO.
    Unmet demand is recorded, not silently carried as negative inventory."""
    lots = [list(x) for x in opening_lots]
    rows = []
    for i, rate in enumerate(rates):
        d = as_of + timedelta(days=i)
        expired = sum(q for expiry, q in lots if expiry is not None and expiry < d)
        lots = [[e, q] for e, q in lots if e is None or e >= d]
        received = arrivals.get(d, 0)
        if received:
            lots.append([None, received])
        lots.sort(key=lambda x: x[0] or date.max)
        remaining = rate
        for lot in lots:
            used = min(remaining, lot[1])
            lot[1] -= used
            remaining -= used
            if remaining <= 1e-8:
                break
        rows.append({"date": d, "demand": rate, "received": received,
                     "expired": expired, "unmet": max(0, remaining),
                     "balance": sum(q for _, q in lots)})
    return pd.DataFrame(rows)


def analyze(items, events, lots, as_of, stale_days=7, normal_safety=7,
            critical_safety=14, expiry_days=60, excess_days=90):
    items = normalize(items, ITEMS)
    events = normalize(events, EVENTS)
    lots = normalize(lots, LOTS)
    if items.empty:
        raise ValueError("Нет позиций")
    for frame in (items, events, lots):
        for col in ("item_id", "warehouse"):
            frame[col] = frame[col].map(lambda v: required_text(v, col))
    if items.duplicated(["item_id", "warehouse"]).any():
        raise ValueError("Повтор пары item_id + warehouse")
    keys = set(zip(items.item_id, items.warehouse))
    for frame, unique in ((events, "event_id"), (lots, "lot_id")):
        frame[unique] = frame[unique].map(lambda v: required_text(v, unique))
        if set(zip(frame.item_id, frame.warehouse)) - keys:
            raise ValueError("Поставка/серия без соответствующей позиции")
        if frame.duplicated(["item_id", "warehouse", unique]).any():
            raise ValueError("Повтор идентификатора поставки или серии")
    # Common directory: one SKU has one canonical description and packaging.
    for sku, group in items.groupby("item_id"):
        for col in ("item_name", "category", "base_unit", "pack_size"):
            values = pd.to_numeric(group[col], errors="coerce") if col == "pack_size" else group[col].astype(str).str.strip()
            if values.nunique(dropna=False) != 1:
                raise ValueError(f"Справочник {sku}: расхождение {col} между складами")
    end = (pd.Timestamp(as_of) + pd.DateOffset(months=3)).date()
    horizon = (end - as_of).days
    summaries, details, histories, audits = [], {}, {}, []
    for _, row in items.iterrows():
        sku, warehouse = row.item_id, row.warehouse
        key = (sku, warehouse)
        name = str(row.item_name)
        base = {"item_id": sku, "warehouse": warehouse, "item_name": name,
                "category": str(row.category), "base_unit": str(row.base_unit)}
        issues = []
        try:
            required_text(row.item_name, "item_name")
            required_text(row.base_unit, "base_unit")
            if warehouse not in WAREHOUSES or row.category not in CATEGORIES:
                raise ValueError("Неизвестный склад или категория")
            if row.criticality not in ("высокая", "обычная"):
                raise ValueError("criticality: высокая или обычная")
            critical = row.criticality == "высокая"
            pack = number(row.pack_size, "pack_size", 1)
            if not pack.is_integer():
                raise ValueError("pack_size: целое число единиц")
            mult = factor(row.quantity_unit, pack)
            stock = number(row.current_stock, "current_stock") * mult
            avg = number(row.avg_monthly_usage, "avg_monthly_usage") * mult
            price = number(row.unit_price, "unit_price")
            if price <= 0:
                issues.append("Не задана положительная цена; бюджетный расчёт недоступен")
            lead = number(row.lead_time_days, "lead_time_days")
            if lead != int(lead) or lead > 365:
                raise ValueError("lead_time_days: целое число 0–365")
            lead = int(lead)
            contract = number(row.contract_available, "contract_available") * mult
            requests = number(row.additional_requests, "additional_requests") * mult
            updated = day(row.updated_at, "updated_at")
            if updated > as_of:
                raise ValueError("Дата выгрузки позже даты расчёта")
            age = (as_of - updated).days
            if age > stale_days:
                issues.append(f"Выгрузка устарела: {age} дн.")
            hist = history(row, items.columns, as_of, mult)
            histories[key] = hist
            if not hist:
                issues.append("Нет истории: введённый средний расход")
            elif len(hist) < 3 or max(hist) != (pd.Timestamp(as_of.replace(day=1)) - pd.DateOffset(months=1)).date():
                issues.append("История короткая или не обновлена")
            declared_months = [date(int(c[6:10]),int(c[11:13]),1) for c in items.columns if re.fullmatch(r"usage_\d{4}_\d{2}", c)]
            declared_months = [d for d in declared_months if d < as_of.replace(day=1)]
            expected_months = list(pd.date_range(min(declared_months), as_of.replace(day=1), freq="MS", inclusive="left").date) if declared_months else []
            missing_months = [d for d in expected_months if d not in hist]
            history_coverage = 100 * len(hist) / len(expected_months) if expected_months else 0
            if missing_months:
                issues.append("Пропущенные месяцы истории: " + ", ".join(d.strftime("%Y-%m") for d in missing_months))
            if avg == 0 and not any(hist.values()):
                issues.append("Нулевой расход: подтвердите отсутствие потребности")
            pct = number(optional(row, "adjustment_pct", 0), "adjustment_pct", -100)
            if pct > 1000:
                raise ValueError("adjustment_pct: максимум 1000%")
            reason = str(optional(row, "adjustment_reason", "")).strip()
            if pct and not reason:
                raise ValueError("Для корректировки требуется причина")
            safety_days = number(optional(row, "safety_days", critical_safety if critical else normal_safety), "safety_days")
            if safety_days > 180:
                raise ValueError("safety_days: максимум 180")
            minimum = number(optional(row, "min_stock", 0), "min_stock") * mult
            rates, methods = [], set()
            for i in range(max(horizon, min(lead + math.ceil(safety_days) + 1, 546))):
                d = as_of + timedelta(days=i)
                monthly, method = baseline(hist, d, avg)
                methods.add(method)
                rates.append(monthly * (1 + pct / 100) / calendar.monthrange(d.year, d.month)[1])
            daily = mean(rates[:min(28, horizon)])
            values = list(hist.values())[-12:]
            cv = pstdev(values) / mean(values) if len(values) >= 2 and mean(values) else 0
            # Explicit heuristic, not a statistically calibrated service level.
            safety = math.ceil(max(minimum, daily * safety_days * (1 + min(cv, 1))))
            relevant = events[(events.item_id == sku) & (events.warehouse == warehouse)]
            signatures = set()
            duplicate_candidate = False
            for _, e in relevant.iterrows():
                if e.status not in ("confirmed", "planned", "requested"):
                    continue
                signature = (e.status, str(e.delivery_date).strip(),
                             number(e.quantity, "quantity") * factor(e.quantity_unit, pack))
                if signature in signatures:
                    duplicate_candidate = True
                signatures.add(signature)
            if duplicate_candidate:
                issues.append("Возможный дубль поставки или заявки: совпадают статус, дата и количество")
            arrivals, planned, requested = {}, 0, requests
            for _, e in relevant.iterrows():
                if e.status not in STATUS:
                    raise ValueError("Неизвестный статус поставки")
                qty = number(e.quantity, "quantity") * factor(e.quantity_unit, pack)
                if e.status == "confirmed":
                    d = day(e.delivery_date, "delivery_date")
                    if d < as_of:
                        issues.append(f"Просроченная подтверждённая поставка {e.event_id}; не учтена")
                        continue
                    arrivals[d] = arrivals.get(d, 0) + qty
                elif e.status == "planned":
                    planned += qty
                elif e.status == "requested":
                    requested += qty
            series = lots[(lots.item_id == sku) & (lots.warehouse == warehouse)]
            opening, expiring, expired_now = [], 0, 0
            for _, lot in series.iterrows():
                expiry = day(lot.expiry_date, "expiry_date")
                qty = number(lot.quantity, "quantity") * factor(lot.quantity_unit, pack)
                opening.append((expiry, qty))
                if expiry < as_of:
                    expired_now += qty
                elif expiry <= as_of + timedelta(days=expiry_days):
                    expiring += qty
            total_lots = sum(q for _, q in opening)
            if total_lots > stock + 1e-6:
                raise ValueError("Сумма серий превышает остаток")
            if stock - total_lots > 1e-6:
                issues.append("Не весь остаток разбит на серии; сроки годности неполные")
                opening.append((None, stock - total_lots))
            if arrivals:
                issues.append("Сроки годности будущих поставок неизвестны")
            sim = simulate(as_of, rates, opening, arrivals)
            visible = sim.iloc[:horizon].copy()
            details[key] = visible
            shortage = visible[visible.unmet > 1e-7]
            low = visible[visible.balance < safety - 1e-7]
            first = None if shortage.empty else shortage.iloc[0].date
            below = None if low.empty else low.iloc[0].date
            next_delivery = min((d for d, qty in arrivals.items() if d >= as_of and qty > 0), default=None)
            next_after = min((d for d, qty in arrivals.items() if first and d > first and qty > 0), default=None)
            gap = (next_after - first).days if first and next_after else None
            if first:
                status = "Красный" if critical or (first - as_of).days <= lead else "Жёлтый"
                explanation = f"Неудовлетворённая потребность с {first}"
                action = "Уточнить ускорение поставки / возможное согласованное перераспределение"
            elif below:
                status, explanation = "Жёлтый", f"Ниже страхового запаса с {below}"
                action = "Проверить срок пополнения и необходимость дозаказа"
            elif expired_now or expiring or visible.expired.sum() > 0:
                status, explanation = "Жёлтый", "Есть серии с риском истечения срока"
                action = "Проверить серии и план расхода по FEFO"
            elif daily > 0 and stock - expired_now > daily * excess_days:
                status, explanation = "Жёлтый", "Остаток превышает заданный горизонт расхода"
                action = "Проверить излишек; не увеличивать запас без обоснования"
            elif daily == 0 and stock > 0:
                status, explanation = "Жёлтый", "Запас при нулевом прогнозе"
                action = "Уточнить потребность и сроки годности"
            else:
                status, explanation, action = "Зелёный", "Нет выявленных рисков в расчётном горизонте", "Проверять при обновлении данных"
            if gap:
                explanation += f"; до следующей поставки {gap} дн."
            # A pre-lead gap is not solved by a purchase arriving at normal lead time.
            lead_index = min(lead, len(sim)-1)
            check_end = min(len(sim), max(lead_index + 1, lead + math.ceil(safety_days) + 1))
            window = sim.iloc[lead_index:check_end]
            # Conservative replenishment at standard lead: restore buffer at worst point,
            # plus unmet demand during that window (not historical unmet demand).
            quantity = max(0, safety - float(window.balance.min()) + float(window.unmet.sum()))
            if quantity < 1e-7:
                quantity = 0
            qty = math.ceil(quantity / pack) * pack
            if first and (first - as_of).days < lead:
                action += "; обычный срок закупки не закрывает ранний разрыв"
            if qty > 0:
                action += "; проверить дозаказ" if contract >= qty else "; проверить дозаказ и новую закупку" if contract > 0 else "; проверить новую закупку"
            quality_block = age > stale_days or duplicate_candidate or any("Просроченная" in s for s in issues)
            if quality_block:
                action = "Сначала актуализировать данные; " + action
            # Keep calculated supply risk separate from evidence quality.
            coverage_status = ("Дефицит" if first else "Ниже страхового запаса" if below
                               else "Достаточно по расчёту")
            excess_flag = (daily > 0 and stock - expired_now > daily * excess_days) or (daily == 0 and stock > 0)
            expiry_flag = bool(expired_now or expiring or visible.expired.sum() > 1e-7)
            risks = []
            if first:
                risks.append(f"Дефицит с {first}")
            if below:
                risks.append(f"Ниже страхового запаса с {below}")
            if excess_flag:
                risks.append("Возможный излишек / запас при нулевом расходе")
            if expiry_flag:
                risks.append("Риск сроков годности")
            if quality_block:
                qty = None
                if status == "Зелёный":
                    status = "Серый"
                    explanation = "Обеспеченность по расчёту достаточна, но требуется актуализация"
            quality_status = ("Расчёт условный — обновить данные" if quality_block else
                              "Есть замечания" if issues else "Без замечаний")
            summary = {**base, "priority": status, "criticality": row.criticality,
                       "explanation": f"{warehouse}: {explanation}", "action": action,
                       "current_stock": stock, "usable_stock": stock - expired_now,
                       "forecast_3m": float(visible.demand.sum()), "shortage_date": first,
                       "below_safety_date": below, "next_delivery": next_delivery,
                       "gap_days": gap, "unmet_days": len(shortage),
                       "unmet_qty": float(visible.unmet.sum()), "safety_stock": safety,
                       "confirmed_3m": sum(q for d, q in arrivals.items() if d < end),
                       "contract_available": contract, "planned": planned, "requests": requested,
                       "expiring": expiring, "expired_now": expired_now,
                       "projected_expired": float(visible.expired.sum()),
                       "suggested_qty": qty, "suggested_cost": qty * price if qty is not None and price > 0 else None,
                       "unit_price": price, "pack_size": pack, "updated_at": updated,
                       "quality": "; ".join(issues) or "OK", "quality_status": quality_status,
                       "coverage_status": coverage_status, "excess_status": "Возможный излишек" if excess_flag else "Не выявлен",
                       "expiry_status": "Требует внимания" if expiry_flag else "Не выявлен",
                       "all_risks": "; ".join(risks) or "Не выявлены по расчёту",
                       "history_coverage": history_coverage, "missing_months": len(missing_months),
                       "history_months": len(hist), "adjustment_pct": pct,
                       "adjustment_reason": reason, "method": "; ".join(sorted(methods)),
                       "cv": cv, "lead_time_days": lead, "safety_days": safety_days}
            summaries.append(summary)
            audits.append({**base, **backtest(hist)})
        except (ValueError, TypeError, OverflowError) as exc:
            summaries.append({**base, "priority": "Серый", "criticality": str(row.criticality),
                              "explanation": f"{warehouse}: расчёт невозможен",
                              "action": "Исправить исходные данные", "quality": str(exc),
                              "quality_status": "Расчёт заблокирован", "coverage_status": "Не рассчитано",
                              "excess_status": "Не рассчитано", "expiry_status": "Не рассчитано",
                              "all_risks": "Не рассчитаны"})
    result = pd.DataFrame(summaries)
    for col in ["shortage_date", "below_safety_date", "suggested_qty", "suggested_cost", "pack_size",
                "unit_price", "forecast_3m", "expiring", "projected_expired", "current_stock"]:
        if col not in result:
            result[col] = None
    result["_rank"] = result.priority.map({p: i for i, p in enumerate(PRIORITIES)})
    result["_critical"] = (result.criticality != "высокая").astype(int)
    result["_date"] = pd.to_datetime(result.shortage_date, errors="coerce").fillna(
        pd.to_datetime(result.below_safety_date, errors="coerce"))
    result = result.sort_values(["_rank", "_critical", "_date"], na_position="last").drop(columns=["_rank", "_critical", "_date"])
    return result.reset_index(drop=True), details, histories, pd.DataFrame(audits)


def allocate_budget(result, budget):
    """Greedy indicative allocation; no actual orders; whole packs only."""
    remaining = number(budget, "budget")
    rows = []
    for _, r in result.iterrows():
        qty, cost = r.get("suggested_qty"), r.get("suggested_cost")
        allocated, spent = 0, 0.0
        if r.priority in ("Красный", "Жёлтый") and pd.notna(qty) and pd.notna(cost) and qty > 0 and cost > 0:
            pack, price = int(r.pack_size), float(r.unit_price)
            allocated = min(int(qty) // pack, math.floor((remaining + 1e-8) / (pack * price))) * pack
            spent = allocated * price
            remaining = max(0, remaining - spent)
        rows.append({"item_id": r.item_id, "warehouse": r.warehouse, "item_name": r.item_name,
                     "priority": r.priority, "suggested_qty": qty, "allocated_qty": allocated,
                     "allocated_cost": spent, "remaining_budget": remaining})
    return pd.DataFrame(rows)


def demo(as_of):
    """Synthetic quantities only. No actual organization's data."""
    rows, events, lots = [], [], []
    past = [(pd.Timestamp(as_of.replace(day=1)) - pd.DateOffset(months=i)).date() for i in range(36, 0, -1)]
    examples = [
        ("D01", "Препарат А (демо)", WAREHOUSES[0], CATEGORIES[0], 600, 300, 10, 12, 0, "высокая"),
        ("D01", "Препарат А (демо)", WAREHOUSES[1], CATEGORIES[0], 100, 300, 10, 12, 200, "высокая"),
        ("D02", "Препарат Б (демо)", WAREHOUSES[0], CATEGORIES[0], 900, 90, 5, 14, 0, "обычная"),
        ("D03", "Расходный материал (демо)", WAREHOUSES[1], CATEGORIES[1], 350, 160, 10, 8, 50, "обычная"),
    ]
    for sku, name, wh, cat, stock, avg, pack, lead, contract, crit in examples:
        r = dict(zip(ITEMS, [sku, name, wh, cat, "ед.", "base", pack, stock, avg, 12, lead, contract, 0, crit, as_of.isoformat()]))
        for i, d in enumerate(past):
            seasonal = 1 if sku == "D01" else 1 + .25 * math.cos((d.month - 1) * math.pi / 6)
            r[f"usage_{d:%Y_%m}"] = round(avg * seasonal * (1 if sku == "D01" else 1 + (i % 5 - 2) * .03))
        rows.append(r)
        expiry = as_of + timedelta(days=25 if sku == "D02" else 365)
        lots.append([sku, wh, "L1", expiry.isoformat(), stock, "base"])
    # The same item at a different location must not mask this shortage.
    events.append(["D01", WAREHOUSES[1], "E1", "confirmed", (as_of + timedelta(days=16)).isoformat(), 300, "base"])
    events.append(["D01", WAREHOUSES[1], "E2", "planned", (as_of + timedelta(days=3)).isoformat(), 200, "base"])
    events.append(["D03", WAREHOUSES[1], "E3", "requested", "", 40, "base"])
    return pd.DataFrame(rows), pd.DataFrame(events, columns=EVENTS), pd.DataFrame(lots, columns=LOTS)
