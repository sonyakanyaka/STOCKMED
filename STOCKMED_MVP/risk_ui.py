"""Accessible, escaped HTML for independent inventory risk cards."""
from html import escape

ICONS = {
    "coverage": '<path d="M3 7l9-4 9 4v10l-9 4-9-4zM3 7l9 4 9-4M12 11v10"/><path d="m15 15 1.5 1.5L19 14"/>',
    "excess": '<rect x="3" y="12" width="8" height="8" rx="1"/><rect x="13" y="12" width="8" height="8" rx="1"/><rect x="8" y="3" width="8" height="7" rx="1"/>',
    "expiry": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 3v4m10-4v4M3 10h18m-9 3v4l3 1"/>',
    "quality": '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 4 16 4 16 0V5M4 12c0 4 16 4 16 0"/>',
}

STATUS_COLORS = {
    "Достаточно по расчёту": "good",
    "Дефицит": "danger",
    "Ниже страхового запаса": "warning",
    "Возможный излишек": "warning",
    "Требует внимания": "warning",
    "Не выявлен": "good",
    "Без замечаний": "good",
    "Есть замечания": "warning",
    "Расчёт условный — обновить данные": "warning",
    "Расчёт заблокирован": "danger",
}

RISK_CSS = """
.sm-risk-grid {display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:6px 0 16px}
.sm-risk-card {border:1px solid #d7e5ed;background:#fff;border-radius:15px;padding:17px 19px;min-height:120px;display:flex;flex-direction:column;gap:8px;box-shadow:0 3px 12px rgba(37,76,101,.04)}
.sm-risk-icon {width:27px;height:27px;color:#526a79;display:block}
.sm-risk-label {color:#526a79;font-size:.86rem;font-weight:550;line-height:1.35}
.sm-risk-value {display:flex;align-items:flex-start;gap:8px;font-size:1.03rem;font-weight:700;line-height:1.4;overflow-wrap:anywhere}
.sm-risk-dot {width:9px;height:9px;border-radius:50%;background:currentColor;flex:none;margin-top:.39em}
.sm-risk-good {color:#23735e}
.sm-risk-warning {color:#906013}
.sm-risk-danger {color:#a73540}
.sm-risk-neutral {color:#526a79}
.sm-risk-list {border:1px solid #d7e5ed;background:#f7fafc;border-radius:14px;padding:14px 18px;margin:4px 0 10px;color:#182c3b}
.sm-risk-list h3 {font-size:1rem;margin:0 0 8px;padding:0}
.sm-risk-list ul {padding-left:1.25rem;margin:0;line-height:1.55}
.sm-risk-list li+li {margin-top:5px}
@media (max-width:640px) {.sm-risk-grid {grid-template-columns:1fr;gap:9px}.sm-risk-card {min-height:0;padding:14px 16px}}
"""


def risk_cards_html(row):
    fields = (
        ("Обеспеченность", "coverage", row.coverage_status),
        ("Избыточность", "excess", row.excess_status),
        ("Сроки годности", "expiry", row.expiry_status),
        ("Качество данных", "quality", row.quality_status),
    )
    parts = ['<section class="sm-risk-grid" aria-label="Независимая оценка рисков">']
    for label, icon, value in fields:
        value = str(value)
        color = STATUS_COLORS.get(value, "neutral")
        parts.append(
            f'<div class="sm-risk-card"><svg class="sm-risk-icon" viewBox="0 0 24 24" fill="none" '
            f'stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" '
            f'aria-hidden="true">{ICONS[icon]}</svg><div class="sm-risk-label">{escape(label)}</div>'
            f'<div class="sm-risk-value sm-risk-{color}"><span class="sm-risk-dot" aria-hidden="true"></span>'
            f'<span>{escape(value)}</span></div></div>'
        )
    parts.append('</section>')
    risks = [s.strip() for s in str(row.all_risks).split(";") if s.strip()]
    parts.append('<section class="sm-risk-list" aria-label="Все выявленные риски"><h3>Все выявленные риски</h3><ul>')
    parts.extend(f'<li>{escape(risk)}</li>' for risk in risks)
    parts.append('</ul></section>')
    return "".join(parts)
