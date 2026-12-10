from datetime import date, timedelta
from pathlib import Path
import math

import pandas as pd
import pytest

from inventory import (WAREHOUSES, EVENTS, LOTS, analyze, demo, simulate,
                       baseline, backtest, allocate_budget)

TODAY = date(2026, 4, 1)
HOSP, PALL = WAREHOUSES


@pytest.fixture
def data():
    return demo(TODAY)


def result_for(data, sku="D01", wh=PALL, **kwargs):
    result, paths, histories, audit = analyze(*data, TODAY, **kwargs)
    row = result.loc[(result.item_id == sku) & (result.warehouse == wh)].iloc[0]
    return row, paths.get((sku, wh)), result


def test_demo_all_four_positions(data):
    result, paths, histories, audit = analyze(*data, TODAY)
    assert len(result) == len(paths) == len(histories) == len(audit) == 4
    assert len(paths["D01", PALL]) == 91


def test_gap_before_confirmed_arrival(data):
    row, path, _ = result_for(data)
    assert row.priority == "Красный"
    assert row.shortage_date == TODAY + timedelta(days=10)
    assert row.gap_days == 6
    assert row.next_delivery == TODAY + timedelta(days=16)
    assert path.loc[path.date < row.next_delivery, "received"].sum() == 0
    assert path.loc[path.date < row.next_delivery, "unmet"].sum() == pytest.approx(60)
    assert path.loc[path.date == row.next_delivery, "received"].item() == 300


def test_same_sku_separate_warehouses(data):
    pall, _, _ = result_for(data)
    hospital, _, _ = result_for(data, wh=HOSP)
    assert pall.current_stock == 100
    assert hospital.current_stock == 600
    assert hospital.shortage_date > pall.shortage_date


def test_contract_and_planned_not_inventory(data):
    row, path, _ = result_for(data)
    assert row.contract_available == 200 and row.planned == 200
    assert path.received.sum() == 300


def test_requests_separate(data):
    row, path, _ = result_for(data, sku="D03")
    assert row.requests == 40
    assert path.received.sum() == 0


def test_arrival_on_day_of_need_prevents_gap():
    path = simulate(TODAY, [10, 10, 10], [(None, 10)],
                    {TODAY + timedelta(days=1): 20})
    assert path.unmet.sum() == 0
    assert path.balance.tolist() == [0, 10, 0]


def test_multiple_arrivals_same_day(data):
    items, events, lots = data
    extra = events.iloc[[0]].copy()
    extra["event_id"] = "E-extra"
    extra["quantity"] = 20
    _, path, _ = result_for((items, pd.concat([events, extra]), lots))
    assert path.received.sum() == 320


def test_cancelled_arrival_excluded(data):
    items, events, lots = data
    events.loc[events.event_id == "E1", "status"] = "cancelled"
    _, path, _ = result_for(data)
    assert path.received.sum() == 0


def test_expiry_and_fefo():
    path = simulate(TODAY, [5, 5, 5], [(TODAY, 8), (None, 10)], {})
    assert path.expired.tolist() == [0, 3, 0]
    assert path.unmet.sum() == 0
    assert path.balance.tolist() == [13, 5, 0]


def test_expired_lot_not_usable(data):
    items, events, lots = data
    mask = (lots.item_id == "D01") & (lots.warehouse == PALL)
    lots.loc[mask, "expiry_date"] = str(TODAY - timedelta(days=1))
    row, path, _ = result_for(data)
    assert row.usable_stock == 0
    assert row.shortage_date == TODAY
    assert path.expired.iloc[0] == 100


def test_lots_cannot_exceed_stock(data):
    items, events, lots = data
    lots.loc[(lots.item_id == "D01") & (lots.warehouse == PALL), "quantity"] = 101
    row, path, _ = result_for(data)
    assert row.priority == "Серый" and path is None


def test_unit_conversion(data):
    items, events, lots = data
    mask = (items.item_id == "D01") & (items.warehouse == PALL)
    cols = ["current_stock", "avg_monthly_usage", "contract_available", "additional_requests"] + [c for c in items if c.startswith("usage_")]
    items[cols] = items[cols].astype(float)
    items.loc[mask, cols] = items.loc[mask, cols] / 10
    items.loc[mask, "quantity_unit"] = "pack"
    events.loc[events.event_id == "E1", ["quantity","quantity_unit"]] = [30, "pack"]
    row, path, _ = result_for(data)
    assert row.current_stock == 100
    assert row.contract_available == 200
    assert path.received.sum() == 300
    assert row.shortage_date == TODAY + timedelta(days=10)


def test_duplicate_warehouse_key_rejected(data):
    items, events, lots = data
    with pytest.raises(ValueError, match="Повтор"):
        analyze(pd.concat([items, items.iloc[[0]]]), events, lots, TODAY)


def test_duplicate_delivery_rejected(data):
    items, events, lots = data
    with pytest.raises(ValueError, match="Повтор"):
        analyze(items, pd.concat([events, events.iloc[[0]]]), lots, TODAY)


def test_orphan_event_rejected(data):
    items, events, lots = data
    events.loc[0,"item_id"] = "unknown"
    with pytest.raises(ValueError, match="без соответствующей"):
        analyze(*data, TODAY)


def test_inconsistent_directory_rejected(data):
    data[0].loc[0,"item_name"] = "other"
    with pytest.raises(ValueError, match="Справочник"):
        analyze(*data, TODAY)


def test_missing_column_rejected(data):
    items, events, lots = data
    with pytest.raises(ValueError, match="Нет столбцов"):
        analyze(items.drop(columns=["warehouse"]), events, lots, TODAY)


@pytest.mark.parametrize("invalid", [-1, float("inf"), "not a number"])
def test_invalid_stock_is_gray(data, invalid):
    items = data[0]
    items["current_stock"] = items.current_stock.astype(object)
    items.loc[1,"current_stock"] = invalid
    row, path, _ = result_for(data)
    assert row.priority == "Серый" and path is None


def test_stale_data_blocks_purchase_quantity(data):
    data[0].loc[1,"updated_at"] = str(TODAY - timedelta(days=8))
    row, _, _ = result_for(data)
    assert "устарела" in row.quality
    assert pd.isna(row.suggested_qty)


def test_overdue_arrival_not_counted(data):
    data[1].loc[0,"delivery_date"] = str(TODAY - timedelta(days=1))
    row, path, _ = result_for(data)
    assert path.received.sum() == 0
    assert "Просроченная" in row.quality
    assert pd.isna(row.suggested_qty)


def test_adjustment_requires_reason(data):
    data[0].loc[1,"adjustment_pct"] = 50
    row, path, _ = result_for(data)
    assert row.priority == "Серый" and path is None


def test_adjustment_changes_demand(data):
    old, _, _ = result_for(data)
    data[0].loc[1,"adjustment_pct"] = 50
    data[0].loc[1,"adjustment_reason"] = "Synthetic change"
    new, _, _ = result_for(data)
    assert new.forecast_3m == pytest.approx(old.forecast_3m * 1.5)
    assert new.shortage_date < old.shortage_date


def test_seasonal_baseline():
    h = {date(2024,4,1):100, date(2025,4,1):200, date(2026,3,1):999}
    assert baseline(h, TODAY, 0)[0] == 150


def test_backtest_no_future_leakage():
    h = {date(2026,i,1):v for i,v in enumerate([10,10,10,20], 1)}
    r = backtest(h)
    assert r["periods"] == 1
    assert r["mape"] == r["wape"] == 50


def test_backtest_zero_actual():
    h = {date(2026,i,1):0 for i in range(1,5)}
    r = backtest(h)
    assert r["mape"] is None and r["wape"] is None


def test_budget_never_exceeds_limit(data):
    _, _, result = result_for(data)
    allocated = allocate_budget(result, 251)
    assert allocated.allocated_cost.sum() <= 251
    for _, row in allocated.iterrows():
        pack = result.loc[(result.item_id == row.item_id) & (result.warehouse == row.warehouse), "pack_size"].item()
        assert row.allocated_qty % pack == 0
    assert allocated.remaining_budget.min() >= 0


def test_inventory_mass_balance(data):
    result, paths, _, _ = analyze(*data, TODAY)
    for (sku, wh), path in paths.items():
        opening = result.loc[(result.item_id == sku) & (result.warehouse == wh), "current_stock"].item()
        expected = opening + path.received.sum() - path.expired.sum() - path.demand.sum() + path.unmet.sum()
        assert path.balance.iloc[-1] == pytest.approx(expected, abs=1e-6)
        assert path.balance.min() >= 0


def test_streamlit_demo_smoke():
    from streamlit.testing.v1 import AppTest
    app = AppTest.from_file(str(Path(__file__).with_name("app.py")), default_timeout=30).run()
    assert not app.exception
    assert not app.error
    assert len(app.metric) >= 4
    assert [b.label for b in app.button if b.key and b.key.startswith("nav_")] == [
        "Панель руководителя", "Разбор позиции", "Серии и качество",
        "Бюджет", "Проверка прогноза", "Исходные данные"]


def test_streamlit_csv_mode_smoke():
    from streamlit.testing.v1 import AppTest
    app = AppTest.from_file(str(Path(__file__).with_name("app.py")), default_timeout=30).run()
    app.radio[0].set_value("CSV").run()
    assert not app.exception
    assert not app.error


def test_russian_display_does_not_change_raw_data(data):
    from ui_labels import display_table
    items, events, lots = data
    original = events.copy(deep=True)
    localized = display_table(events)
    assert "Код позиции" in localized.columns
    assert "Дата поставки" in localized.columns
    assert "Подтверждена" in localized["Статус поставки или заявки"].values
    assert "Базовые единицы" in localized["Единица количества"].values
    pd.testing.assert_frame_equal(events, original)
    assert "Расход: март 2026" in display_table(items).columns
    assert "Годен до" in display_table(lots).columns


def test_all_demo_table_columns_localized(data):
    import re
    from ui_labels import display_table
    result, paths, _, audit = analyze(*data, TODAY)
    allocation = allocate_budget(result, 1000)
    for frame in [*data, result, audit, allocation, *paths.values()]:
        localized = display_table(frame)
        assert not any(re.fullmatch(r"[a-z][a-z0-9_]*", str(c)) for c in localized.columns)
    assert "Без замечаний" in display_table(result)["Качество данных"].values
    assert "🔴 Срочно" in display_table(result)["Приоритет"].values


def test_streamlit_tables_in_russian():
    import re
    from streamlit.testing.v1 import AppTest
    app = AppTest.from_file(str(Path(__file__).with_name("app.py")), default_timeout=30).run()
    assert not app.exception
    assert not app.error
    seen = []
    for index in range(6):
        app.button(key=f"nav_{index}").click().run()
        assert not app.exception
        assert not app.error
        assert app.session_state["active_section"] == index
        for element in app.dataframe:
            cols = list(element.value.columns)
            # Editor keeps raw field keys; its visible labels are configured separately.
            if set(cols) == {"item_id", "item_name", "warehouse", "adjustment_pct", "adjustment_reason", "min_stock", "safety_days"}:
                continue
            seen.extend(cols)
            assert not any(re.fullmatch(r"[a-z][a-z0-9_]*", str(c)) for c in cols), cols
    assert "Годен до" in seen
    assert "Качество данных" in seen
    assert "Остаток бюджета, ₽" in seen


@pytest.mark.parametrize("scenario", ["mixed","stable","shortage","expiry","quality"])
def test_large_demo_scenarios(scenario):
    from demo_scenarios import make_scenario
    from io import BytesIO
    items, events, lots = make_scenario(TODAY, scenario)
    assert len(items) == 60 and items.item_id.nunique() == 30
    assert items.groupby("warehouse").size().tolist() == [30,30]
    assert len([c for c in items if c.startswith("usage_")]) == 36
    result, paths, _, _ = analyze(items, events, lots, TODAY)
    assert len(paths) == len(result) == 60
    assert not result.explanation.str.contains("расчёт невозможен").any()
    if scenario == "stable":
        assert result.unmet_qty.max() < 1e-6
    if scenario in ("mixed", "shortage"):
        assert result.gap_days.notna().any()
        assert result.priority.eq("Красный").any()
    if scenario == "expiry":
        assert result.projected_expired.sum() > 0
        assert result.expired_now.sum() > 0
    if scenario == "quality":
        assert result.quality.str.contains("устарела").any()
        assert result.quality.str.contains("Просроченная").any()
        assert result.quality.str.contains("серии").any()
    # Test the exact three-sheet Excel/CSV input format, including missing cells.
    xlsx = BytesIO()
    with pd.ExcelWriter(xlsx, engine="openpyxl") as writer:
        for name, frame in zip(("items","events","lots"), (items,events,lots)):
            frame.to_excel(writer, sheet_name=name, index=False)
    xlsx.seek(0)
    book = pd.read_excel(xlsx, sheet_name=None)
    csv_frames = [pd.read_csv(BytesIO(frame.to_csv(index=False).encode("utf-8-sig"))) for frame in (items,events,lots)]
    for loaded in ([book[k] for k in ("items","events","lots")],csv_frames):
        actual, _, _, _ = analyze(*loaded, TODAY)
        pd.testing.assert_series_equal(actual.priority, result.priority)
        assert actual.forecast_3m.tolist() == pytest.approx(result.forecast_3m.tolist())


def test_large_demo_seasonal_forecast():
    import calendar
    from demo_scenarios import make_scenario
    day = date(2026,12,10)
    items, events, lots = make_scenario(day, "mixed")
    result, paths, hist, _ = analyze(items, events, lots, day)
    path = paths[("S001", HOSP)].copy()
    path["month"] = path.date.map(lambda d: d.replace(day=1))
    monthly = path.groupby("month").demand.mean()
    full_month = [v*calendar.monthrange(d.year,d.month)[1] for d,v in monthly.items()]
    assert len(set(round(v,2) for v in full_month)) >= 3
    assert full_month[1] > full_month[2] > full_month[3]
    assert len(hist[("S001", HOSP)]) == 36


def test_streamlit_demo_scenario_switch():
    from streamlit.testing.v1 import AppTest
    app = AppTest.from_file(str(Path(__file__).with_name("app.py")), default_timeout=60).run()
    assert not app.exception and not app.error
    app.selectbox(key="demo_scenario").set_value("expiry").run()
    assert not app.exception and not app.error
    assert app.metric[0].value == "60"
    app.button(key="nav_1").click().run()
    assert not app.exception and not app.error


def test_forecast_ui_empty_events_and_overdue():
    from forecast_ui import events_figure, overdue_deliveries, consumption_profile
    from demo_scenarios import make_scenario
    day = date(2026,12,10)
    items, events, lots = make_scenario(day, "mixed")
    result, paths, hist, _ = analyze(items, events, lots, day)
    key = ("S005", HOSP)
    r = result[(result.item_id == key[0]) & (result.warehouse == key[1])].iloc[0]
    assert events_figure(paths[key], r.base_unit) is None
    overdue = overdue_deliveries(events, key, day, r.pack_size)
    assert len(overdue) == 1
    assert overdue.iloc[0]["Просрочка, дн."] == 4
    assert consumption_profile(hist[key])[0] == "Относительно стабильный расход"


def test_forecast_ui_shortage_shading_and_delivery_labels():
    from forecast_ui import balance_figure, shortage_intervals, events_figure
    items, events, lots = demo(TODAY)
    result, paths, _, _ = analyze(items, events, lots, TODAY)
    path = paths[("D01", PALL)]
    runs = shortage_intervals(path)
    assert runs[0] == (TODAY+timedelta(days=10), TODAY+timedelta(days=15))
    fig = balance_figure(path, 50, "ед.")
    assert any(s.type == "rect" for s in fig.layout.shapes)
    assert any("+300" in a.text for a in fig.layout.annotations)
    assert all(any(c in "абвгдежзийклмнопрстуфхцчшщэюя" for c in t.lower()) for t in fig.layout.xaxis.ticktext)
    assert events_figure(path, "ед.") is not None


def test_forecast_ui_weekly_totals_and_partial_week():
    from forecast_ui import weekly_forecast, weekly_figure
    day = date(2026,12,10)
    path = simulate(day, [10]*10, [(None, 200)], {})
    weekly = weekly_forecast(path)
    assert weekly.days.tolist() == [7,3]
    assert weekly.demand.tolist() == [70,30]
    assert weekly.demand.sum() == pytest.approx(path.demand.sum())
    assert "дек." in weekly.label.iloc[0]
    assert len(weekly_figure(weekly, "ед.").data) == 1


def test_forecast_ui_profiles():
    from forecast_ui import consumption_profile, ru_month
    from demo_scenarios import make_scenario
    day = date(2026,12,10)
    items, events, lots = make_scenario(day, "mixed")
    _, _, hist, _ = analyze(items, events, lots, day)
    assert consumption_profile(hist[("S001", HOSP)])[0] == "Выраженная сезонность"
    assert consumption_profile({})[0] == "Недостаточно истории"
    assert ru_month(day) == "дек. 2026"
    zeros = {date(2025,m,1):0 for m in range(1,13)}
    assert consumption_profile(zeros)[0] == "Нулевой расход"
    zeros[date(2025,1,1)] = 100
    assert consumption_profile(zeros)[0] == "Нерегулярный расход"


def test_forecast_ui_overdue_pack_conversion():
    from forecast_ui import overdue_deliveries
    e = pd.DataFrame([["D01",PALL,"E1","confirmed",str(TODAY-timedelta(days=2)),3,"pack"],
                      ["D01",PALL,"E2","planned",str(TODAY-timedelta(days=2)),9,"pack"],
                      ["D01",HOSP,"E3","confirmed",str(TODAY-timedelta(days=2)),9,"pack"]],
                     columns=EVENTS)
    actual = overdue_deliveries(e, ("D01",PALL), TODAY, 10)
    assert actual["Количество в базовых единицах"].tolist() == [30]


def test_v03_risks_independent(data):
    items, events, lots = data
    # Sufficient stock, but unknown expiration of future delivery is a quality issue.
    row, _, _ = result_for(data, wh=HOSP)
    # Force an adequately covered item with a delivery and no excess.
    items.loc[0,"current_stock"] = 400
    lots.loc[(lots.item_id=="D01") & (lots.warehouse==HOSP),"quantity"] = 400
    extra = pd.DataFrame([["D01",HOSP,"E-hosp","confirmed",str(TODAY+timedelta(days=10)),800,"base"]],columns=EVENTS)
    row, _, _ = result_for((items,pd.concat([events,extra]),lots),wh=HOSP)
    assert row.coverage_status == "Достаточно по расчёту"
    assert row.quality_status == "Есть замечания"
    assert row.priority == "Зелёный"


def test_v03_missing_is_not_zero(data):
    items, events, lots = data
    items.loc[1,"usage_2025_10"] = float("nan")
    items.loc[1,"usage_2025_11"] = 0
    row, _, _ = result_for(data)
    assert row.missing_months == 1
    assert row.history_months == 35
    assert row.history_coverage == pytest.approx(35/36*100)
    assert "2025-10" in row.quality and "2025-11" not in row.quality


def test_v03_possible_duplicate_blocks_recommendation(data):
    items, events, lots = data
    extra=events.iloc[[0]].copy()
    extra["event_id"]="E-other-id"
    row,_,_=result_for((items,pd.concat([events,extra]),lots))
    assert "Возможный дубль" in row.quality
    assert pd.isna(row.suggested_qty)
    assert row.quality_status == "Расчёт условный — обновить данные"


def test_v03_multiple_risks(data):
    items, events, lots = data
    lots.loc[(lots.item_id=="D01") & (lots.warehouse==PALL),"expiry_date"]=str(TODAY+timedelta(days=2))
    row,_,_=result_for(data)
    assert "Дефицит" in row.all_risks
    assert "Риск сроков годности" in row.all_risks
    assert row.expiry_status=="Требует внимания"


def test_v03_scenario_no_mutation(data):
    from pilot_tools import scenario_analysis
    snapshots=[x.copy(deep=True) for x in data]
    before,after,rb,ra=scenario_analysis(*data,("D01",PALL),TODAY,25,7)
    assert ra.forecast_3m == pytest.approx(rb.forecast_3m*1.25)
    assert ra.next_delivery==rb.next_delivery+timedelta(days=7)
    assert ra.shortage_date<=rb.shortage_date
    for actual,original in zip(data,snapshots):
        pd.testing.assert_frame_equal(actual,original)
    same1,same2,_,_=scenario_analysis(*data,("D01",PALL),TODAY,0,0)
    pd.testing.assert_frame_equal(same1,same2)


def test_v03_experimental_models_comparable(data):
    from pilot_tools import compare_models, METHODS, experimental_prediction
    _,_,hist,_=analyze(*data,TODAY)
    h=hist[("D01",HOSP)]
    scores=compare_models(h)
    assert len(scores)==len(METHODS)+1
    assert set(scores["Проверено месяцев"])=={12}
    assert (scores["MAE, ед."]>=0).all()
    assert compare_models(dict(list(h.items())[:12])).empty
    for method in METHODS:
        assert experimental_prediction(h,TODAY,method)>=0


def test_v03_pilot_metrics():
    from pilot_tools import pilot_demo,pilot_metrics
    log=pilot_demo(TODAY)
    m=pilot_metrics(log)
    assert m["Окон"]==5
    assert m["Ранних подтверждённых сигналов"]==1
    assert m["Пропущено или поздно"]==2
    assert m["Ложных сигналов"]==1
    assert m["Средняя заблаговременность, дн."]==8
    assert m["Доля обнаруженных заранее, %"]==pytest.approx(100/3)
    assert m["Экономия времени, %"]==pytest.approx(100*(150-50)/150)
    with pytest.raises(ValueError):
        pilot_metrics(pd.concat([log,log.iloc[[0]]]))


def test_v03_ui_scenario_and_models():
    from streamlit.testing.v1 import AppTest
    app=AppTest.from_file(str(Path(__file__).with_name("app.py")),default_timeout=60).run()
    app.button(key="nav_1").click().run()
    app.button(key="whatif_run").click().run()
    assert not app.exception and not app.error
    app.button(key="nav_4").click().run()
    assert not app.exception and not app.error
    assert any("Метод" in x.value.columns for x in app.dataframe)
    assert any("Показатель" in x.value.columns for x in app.dataframe)


def test_v03_risk_cards_independent_and_escaped():
    from types import SimpleNamespace
    from risk_ui import risk_cards_html, RISK_CSS
    row=SimpleNamespace(coverage_status="Дефицит",excess_status="Не выявлен",
        expiry_status="Требует внимания",quality_status="Расчёт условный — обновить данные",
        all_risks="Дефицит с 2026-12-10; Риск сроков годности; <script>alert(1)</script>")
    html=risk_cards_html(row)
    assert html.count('class="sm-risk-card"')==4
    assert html.count('class="sm-risk-icon"')==4
    assert html.count('sm-risk-value sm-risk-danger')==1
    assert html.count('sm-risk-value sm-risk-good')==1
    assert html.count('sm-risk-value sm-risk-warning')==2
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert html.count("<li>")==3
    assert "grid-template-columns:repeat(2,minmax(0,1fr))" in RISK_CSS
    assert "grid-template-columns:1fr" in RISK_CSS


def test_v03_risk_cards_in_position_view():
    from streamlit.testing.v1 import AppTest
    app=AppTest.from_file(str(Path(__file__).with_name("app.py")),default_timeout=60).run()
    app.button(key="nav_1").click().run()
    assert not app.exception and not app.error
    card=next(x.value for x in app.markdown if 'class="sm-risk-grid"' in x.value)
    for label in ("Обеспеченность","Избыточность","Сроки годности","Качество данных","Все выявленные риски"):
        assert label in card
    current = app.selectbox[1].value
    other = ("S005", HOSP) if current != ("S005", HOSP) else ("S001", HOSP)
    app.selectbox[1].set_value(other).run()
    assert not app.exception and not app.error
    card2=next(x.value for x in app.markdown if 'class="sm-risk-grid"' in x.value)
    assert card2.count('class="sm-risk-card"')==4


def test_v03_action_card_preserves_steps_and_escapes():
    from risk_ui import action_box_html
    source = "Сначала актуализировать данные; проверить дозаказ и новую закупку; <script>alert(1)</script>"
    html = action_box_html(source)
    assert 'class="sm-action-box"' in html
    assert "<h3>Что делать</h3>" in html
    assert html.count("<li>") == 3
    assert html.index("Сначала актуализировать данные") < html.index("проверить дозаказ и новую закупку")
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert action_box_html("Проверять при обновлении данных").count("<li>")==1
    assert "Рекомендация недоступна" in action_box_html("")


def test_v03_action_card_in_position_view():
    from streamlit.testing.v1 import AppTest
    app=AppTest.from_file(str(Path(__file__).with_name("app.py")),default_timeout=60).run()
    app.button(key="nav_1").click().run()
    assert not app.exception and not app.error
    card=next(x.value for x in app.markdown if 'class="sm-action-box"' in x.value)
    assert "<h3>Что делать</h3>" in card
    assert "<li>" in card
    assert "Не являются оформленным заказом" in card
