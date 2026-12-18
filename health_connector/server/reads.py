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
