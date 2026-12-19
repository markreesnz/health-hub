"""Read helpers shared by both MCP servers: one day's food log, and daily weight."""
from datetime import datetime
from zoneinfo import ZoneInfo

import hub

NZ = ZoneInfo('Pacific/Auckland')
ITEM_FIELDS = ('id', 'name', 'meal', 'at', 'cal', 'protein', 'carbs', 'fat', 'fibre', 'sugar', 'sodium_mg',
               'grams', 'fermented', 'nutrients', 'source', 'notes')


def _plant_names(item: dict) -> list:
    return [p.get('name') if isinstance(p, dict) else p for p in item.get('plants') or []]


def food_log(day: str | None = None) -> dict:
    day = day or datetime.now(NZ).date().isoformat()
    rec = hub.get('/food', date=day)
    items = []
    for i in rec.get('items') or []:
        row = {k: i[k] for k in ITEM_FIELDS if i.get(k) is not None}
        row['source'] = i.get('source') or 'app'
        row['plants'] = _plant_names(i)
        row['processing'] = (i.get('processing') or {}).get('label')
        items.append(row)
    zoe = rec.get('zoe') or {}
    return {'date': day, 'items': items, 'totals': rec.get('totals') or {},
            'nutrient_totals': rec.get('nutrient_totals') or {}, 'targets': rec.get('targets') or {},
            'zoe': {k: zoe.get(k) for k in ('score', 'plants_week', 'ferments', 'fibre', 'processing_score', 'todo')},
            'eating_window': rec.get('timing') or {}}


def weight(start_date: str | None = None, end_date: str | None = None) -> dict:
    return hub.get('/weight/daily', start=start_date, end=end_date)


def weight_progress() -> dict:
    """Where the weight-loss plan stands: trend, weekly averages, pace and the date 100 kg is reached."""
    cut = hub.get('/cut')
    w, st, waist = cut.get('weight') or {}, cut.get('settings') or {}, cut.get('waist') or {}
    weeks = hub.get('/weight/weekly', weeks=8).get('weeks') or []
    return {'date': cut.get('date'),
            'goal_kg': st.get('goal_weight'), 'start': {'date': st.get('start_date'), 'kg': st.get('start_weight')},
            'trend_kg': w.get('trend'), 'latest_weigh_in': {'date': w.get('scale_date'), 'kg': w.get('scale')},
            'trend_change_7d_kg': w.get('week_change_kg'), 'trend_change_7d_pct': w.get('week_change_pct'),
            'plan_kg_per_week': w.get('target_kg_wk'), 'plan_pct_per_week': st.get('rate_pct_wk'),
            'to_go_kg': w.get('to_go'), 'vs_plan_kg': w.get('vs_plan'),
            'goal_date_at_current_pace': w.get('eta'), 'goal_date_on_plan': w.get('planned_end'),
            'weekly_averages': weeks,
            'waist': {'latest': waist.get('latest'), 'goal_cm': waist.get('goal'), 'due': waist.get('due'),
                      'recent': (waist.get('points') or [])[-6:]},
            'note': 'trend_kg is the smoothed trend; weekly_averages are plain means of weigh-ins Mon-Sun. '
                    'goal_date_at_current_pace uses the last 7 days of trend and is empty when the trend is not falling.'}


def saved_foods(query: str | None = None) -> dict:
    return hub.get('/foods/saved', q=query)
