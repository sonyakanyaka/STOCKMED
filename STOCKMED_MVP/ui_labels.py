"""Russian presentation layer; does not modify input or calculation data."""
import re
import pandas as pd

LABELS = {
    "quality_status": "Состояние данных", "coverage_status": "Обеспеченность по расчёту",
    "excess_status": "Избыточность", "expiry_status": "Риск сроков годности",
    "all_risks": "Все выявленные риски", "history_coverage": "Заполненность истории, %",
    "missing_months": "Пропущено месяцев", "history_months": "Известно месяцев",
    "item_id": "Код позиции", "item_name": "Наименование", "warehouse": "Склад",
    "category": "Категория", "base_unit": "Базовая единица",
    "quantity_unit": "Единица количества", "pack_size": "Единиц в упаковке",
    "current_stock": "Фактический остаток", "avg_monthly_usage": "Средний расход за месяц",
    "unit_price": "Цена базовой единицы, ₽", "lead_time_days": "Срок пополнения, дн.",
    "contract_available": "Свободный объём договора", "additional_requests": "Дополнительные заявки",
    "criticality": "Критичность", "updated_at": "Дата обновления",
    "event_id": "Код события", "status": "Статус поставки или заявки",
    "delivery_date": "Дата поставки", "quantity": "Количество", "lot_id": "Номер серии",
    "expiry_date": "Годен до", "min_stock": "Минимальный запас",
    "safety_days": "Страховой период, дн.", "adjustment_pct": "Поправка потребности, %",
    "adjustment_reason": "Причина корректировки", "priority": "Приоритет",
    "explanation": "Причина предупреждения", "action": "Рекомендуемое действие",
    "usable_stock": "Годный остаток", "forecast_3m": "Потребность за 3 месяца",
    "shortage_date": "Дата первого дефицита", "below_safety_date": "Дата снижения ниже страхового запаса",
    "next_delivery": "Ближайшая поставка", "gap_days": "Дней от дефицита до следующей поставки",
    "unmet_days": "Дней с дефицитом", "unmet_qty": "Неудовлетворённая потребность",
    "safety_stock": "Страховой запас", "confirmed_3m": "Подтверждённые поставки за 3 месяца",
    "planned": "Неподтверждённый объём", "requests": "Объём заявок",
    "expiring": "Запас с истекающим сроком", "expired_now": "Уже просрочено",
    "projected_expired": "Прогноз неиспользованного запаса к истечению срока",
    "suggested_qty": "Рекомендуемое количество", "suggested_cost": "Оценка стоимости, ₽",
    "quality": "Качество данных", "method": "Метод прогноза", "cv": "Коэффициент вариации",
    "date": "Дата", "demand": "Потребность", "received": "Поступление",
    "expired": "Истечение срока", "unmet": "Неудовлетворённая потребность",
    "balance": "Остаток на конец периода", "week": "Неделя", "month": "Месяц",
    "period": "Период", "usage": "Расход", "type": "Вид данных",
    "periods": "Проверено месяцев", "wape": "Взвешенная абсолютная ошибка (WAPE), %",
    "mape": "Средняя абсолютная процентная ошибка (MAPE), %",
    "mape_periods": "Месяцев для расчёта MAPE",
    "allocated_qty": "Количество в рамках бюджета", "allocated_cost": "Выделено средств, ₽",
    "remaining_budget": "Остаток бюджета, ₽", "snapshot_date": "Дата снимка данных",
    "alert_date": "Дата предупреждения", "actual_shortage_date": "Дата фактического дефицита",
    "alert_confirmed": "Предупреждение подтверждено", "manual_minutes": "Ручной расчёт, мин.",
    "stockmed_minutes": "Расчёт в СТОКМЕД, мин.",
}
MONTHS = ["январь", "февраль", "март", "апрель", "май", "июнь", "июль",
          "август", "сентябрь", "октябрь", "ноябрь", "декабрь"]
VALUES = {
    "quantity_unit": {"base": "Базовые единицы", "pack": "Упаковки"},
    "status": {"confirmed": "Подтверждена", "planned": "Не подтверждена",
               "requested": "Заявка подразделения", "cancelled": "Отменена"},
    "quality": {"OK": "Без замечаний"},
    "priority": {"Красный": "🔴 Срочно", "Жёлтый": "🟡 Внимание",
                 "Зелёный": "🟢 Риски не выявлены", "Серый": "⚪ Проверить данные"},
}

def label(column):
    match = re.fullmatch(r"usage_(\d{4})_(0[1-9]|1[0-2])", str(column))
    if match:
        year, month = match.groups()
        return f"Расход: {MONTHS[int(month)-1]} {year}"
    return LABELS.get(column, column)

def localize_message(value):
    if not isinstance(value, str):
        return value
    # Error messages may contain raw schema field names; preserve unknown codes.
    return re.sub(r"\b(?:[A-Za-z][A-Za-z0-9_]*|usage_\d{4}_\d{2})\b",
                  lambda m: str(label(m.group())), value)

def display_table(frame, *, round_values=True):
    """Return a presentation copy; leave raw Excel/CSV input schema intact."""
    result = frame.copy()
    for col, values in VALUES.items():
        if col in result:
            result[col] = result[col].map(lambda v: values.get(v, v) if isinstance(v, str) else v)
    if "quality" in result:
        result["quality"] = result["quality"].map(localize_message)
    if round_values:
        for col in result.select_dtypes(include=["floating"]).columns:
            result[col] = result[col].round(2)
    return result.rename(columns=label)
