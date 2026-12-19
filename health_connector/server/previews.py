"""Preview → apply for the two writes (log a drink, log a meal), like the Finance connector.

A preview computes exactly what would be saved and stores it as a draft; apply saves that
draft only. Retrying apply with the same preview_id and request_id is safe: the hub write
is keyed by an id derived from the request_id, so it lands once.
"""
import hashlib
import json
import os
import re
import time
import uuid
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import hub
from hub import HealthError

PREVIEW_TTL_SECONDS = 24 * 3600
MEALS = ('breakfast', 'lunch', 'dinner', 'snack')
NZ = ZoneInfo('Pacific/Auckland')


def _dir(name: str) -> Path:
    path = Path(os.environ.get('HEALTH_RUNTIME', '/data')) / name
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


def _write(path: Path, data: dict) -> None:
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, indent=2))
    os.replace(tmp, path)


def _prune() -> None:
    cutoff = time.time() - 7 * 24 * 3600
    for path in _dir('previews').glob('*.json'):
        if path.stat().st_mtime < cutoff:
            path.unlink(missing_ok=True)


def _fingerprint(drinks: list, exclude_id: str | None = None) -> str:
    kept = sorted((d for d in drinks if d.get('id') != exclude_id), key=lambda d: d.get('id', ''))
    return hashlib.sha256(json.dumps(kept, sort_keys=True).encode()).hexdigest()


def _hub_id(request_id: str) -> str:
    return hashlib.sha256(request_id.encode()).hexdigest()[:16]


def _save_draft(action: str, fields: dict, **extra) -> dict:
    _prune()
    draft = {'preview_id': uuid.uuid4().hex, 'action': action, 'fields': fields,
             'created_at': time.time(), **extra}
    _write(_dir('previews') / (draft['preview_id'] + '.json'), draft)
    return draft


def preview_drink(time_hhmm: str | None = None, day: str | None = None, std: float | None = None,
                  kind: str = 'wine', note: str | None = None) -> dict:
    body = {k: v for k, v in {'time': time_hhmm, 'date': day, 'std': std, 'kind': kind, 'note': note}.items()
            if v is not None}
    after = hub.post('/alcohol/drink', {**body, 'dry_run': True})
    drink, resolved = after['drink'], after['day']['date']
    before = hub.get('/alcohol', date=resolved)['day']['drinks']
    fields = {'date': resolved, 'time': drink['time'], 'kind': drink['kind'], 'std': drink['std']}
    if 'note' in drink:
        fields['note'] = drink['note']
    draft = _save_draft('log_drink', fields, fingerprint=_fingerprint(before))
    return {'status': 'preview', 'preview_id': draft['preview_id'], 'would_log': fields,
            'day_after': {k: after['day'][k] for k in ('date', 'weekday', 'std', 'broken')},
            'week_after': {k: after['week'][k] for k in ('std', 'drink_days', 'dry_days', 'unknown_days', 'broken')},
            'reset': after['reset'],
            'message': 'Nothing saved yet. Apply with health_apply only if Mark asked to log this drink. '
                       '"broken" lists rules this drink breaks; report them plainly, without judgement.'}


def preview_meal(text: str, meal: str, day: str | None = None, at: str | None = None) -> dict:
    if meal not in MEALS:
        raise HealthError(f'meal must be one of {", ".join(MEALS)}')
    day = day or datetime.now(NZ).date().isoformat()
    date.fromisoformat(day)
    if not text.strip() or len(text) > 1000:
        raise HealthError('Describe the meal in 1–1000 characters.')
    items = hub.post('/food/parse', {'text': text})['items']
    if not items:
        raise HealthError('The food parser returned nothing for that text.')
    if at is not None and not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', at):
        raise HealthError('time eaten must be HH:MM')
    draft = _save_draft('log_meal', {'day': day, 'meal': meal, 'items': items, 'text': text, 'at': at})
    totals = {k: round(sum(i.get(k) or 0 for i in items)) for k in ('cal', 'protein', 'carbs', 'fat')}
    return {'status': 'preview', 'preview_id': draft['preview_id'], 'day': day, 'meal': meal,
            'items': [{**{k: i.get(k) for k in ('name', 'cal', 'protein', 'carbs', 'fat', 'fibre', 'fermented')},
                       'plants': [p.get('name') if isinstance(p, dict) else p for p in i.get('plants') or []],
                       'processing': (i.get('processing') or {}).get('label')}
                      for i in items],
            'totals': totals,
            'processed': [f"{i.get('name')} ({(i.get('processing') or {}).get('label')})" for i in items
                          if (i.get('processing') or {}).get('level') in ('medium', 'high')],
            'message': 'Nothing saved yet. Check the portions with Mark if any look wrong (re-preview with clearer '
                       'text), then apply with health_apply.'}


DUPLICATE_MINUTES = 15
FOOD_FIELDS = ('name', 'cal', 'protein', 'carbs', 'fat', 'fibre', 'sugar', 'sodium_mg', 'grams', 'nutrients',
               'plants', 'fermented', 'nova', 'notes')


def _norm(name) -> str:
    return re.sub(r'[^a-z0-9]+', ' ', str(name or '').lower()).strip()


def _minutes(hhmm) -> int | None:
    try:
        h, m = (int(x) for x in str(hhmm).split(':')[:2])
        return h * 60 + m
    except (TypeError, ValueError):
        return None


def possible_duplicates(new_items: list, logged: list, at: str | None) -> list:
    """Logged items with the same name as a new one, eaten within 15 minutes of it (or with no time)."""
    t, out = _minutes(at), []
    for n in new_items:
        for i in logged:
            if _norm(i.get('name')) != _norm(n.get('name')):
                continue
            ti = _minutes(i.get('at'))
            if t is None or ti is None or abs(t - ti) <= DUPLICATE_MINUTES:
                out.append({'name': i.get('name'), 'at': i.get('at'), 'cal': i.get('cal'),
                            'source': i.get('source') or 'app', 'id': i.get('id')})
    return out


def preview_food(items: list, meal: str, day: str | None = None, at: str | None = None) -> dict:
    """Claude's own numbers (staple, label, USDA, MacroFactor history) for each food eaten; the hub only
    adds ZOE inputs that are missing. Flags a likely duplicate already in the log."""
    if meal not in MEALS:
        raise HealthError(f'meal must be one of {", ".join(MEALS)}')
    now = datetime.now(NZ)
    day = day or now.date().isoformat()
    date.fromisoformat(day)
    if at is not None and not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', at):
        raise HealthError('time eaten must be HH:MM')
    if at is None and day == now.date().isoformat():
        at = now.strftime('%H:%M')
    if not items or len(items) > 30:
        raise HealthError('Give 1-30 foods.')
    clean = []
    for i in items:
        row = {k: i[k] for k in FOOD_FIELDS if i.get(k) is not None}
        if not str(row.get('name') or '').strip():
            raise HealthError('Each food needs a name.')
        if row.get('plants') is not None:
            row['plants'] = [{'name': str(p), 'kind': 'plant'} if not isinstance(p, dict) else p for p in row['plants']]
        row['source'] = 'claude'
        clean.append(row)
    enriched = hub.post('/food/enrich', {'items': clean})['items']
    logged = hub.get('/food', date=day).get('items') or []
    dups = possible_duplicates(enriched, logged, at)
    draft = _save_draft('log_food', {'day': day, 'meal': meal, 'items': enriched, 'at': at})
    totals = {k: round(sum(i.get(k) or 0 for i in enriched), 1) for k in ('cal', 'protein', 'carbs', 'fat', 'fibre')}
    return {'status': 'preview', 'preview_id': draft['preview_id'], 'day': day, 'meal': meal, 'time_eaten': at,
            'items': [{**{k: i.get(k) for k in ('name', 'cal', 'protein', 'carbs', 'fat', 'fibre', 'fermented')},
                       'micros_given': len(i.get('nutrients') or {}),
                       'plants': [p.get('name') if isinstance(p, dict) else p for p in i.get('plants') or []],
                       'processing': (i.get('processing') or {}).get('label')}
                      for i in enriched],
            'totals': totals, 'possible_duplicates': dups,
            'message': 'Nothing saved yet. ' + (
                'A food with the same name is already logged within 15 minutes: tell Mark it looks like a '
                'duplicate and apply only if he confirms. ' if dups else '') +
                'Apply with health_apply.'}


def _clean_food(items: list) -> list:
    if not items or len(items) > 30:
        raise HealthError('Give 1-30 foods.')
    clean = []
    for i in items:
        row = {k: i[k] for k in FOOD_FIELDS if i.get(k) is not None}
        if not str(row.get('name') or '').strip():
            raise HealthError('Each food needs a name.')
        if row.get('plants') is not None:
            row['plants'] = [{'name': str(p), 'kind': 'plant'} if not isinstance(p, dict) else p for p in row['plants']]
        row['source'] = 'claude'
        clean.append(row)
    return clean


def _logged_item(day: str, item_id: str) -> tuple[dict, dict]:
    date.fromisoformat(day)
    log = hub.get('/food', date=day)
    item = next((i for i in log.get('items') or [] if i.get('id') == item_id), None)
    if item is None:
        raise HealthError(f'No food with id {item_id} on {day}. Read the day with health_food_log for ids.')
    return log, item


def _brief(i: dict) -> dict:
    return {k: i.get(k) for k in ('id', 'name', 'meal', 'at', 'cal', 'protein', 'fibre', 'source') if i.get(k) is not None}


def preview_edit_food(day: str, item_id: str, items: list, meal: str | None = None, at: str | None = None) -> dict:
    """Replace one logged food with Claude's own numbers (one or more items); meal and time stay unless given."""
    if meal is not None and meal not in MEALS:
        raise HealthError(f'meal must be one of {", ".join(MEALS)}')
    if at is not None and not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', at):
        raise HealthError('time eaten must be HH:MM')
    log, old = _logged_item(day, item_id)
    enriched = hub.post('/food/enrich', {'items': _clean_food(items)})['items']
    fields = {'day': day, 'id': item_id, 'items': enriched, 'meal': meal, 'at': at}
    draft = _save_draft('edit_food', fields, replaces=_brief(old))
    new_cal = sum(i.get('cal') or 0 for i in enriched)
    day_cal = (log.get('totals') or {}).get('cal') or 0
    return {'status': 'preview', 'preview_id': draft['preview_id'], 'day': day,
            'replaces': _brief(old),
            'with': [{**{k: i.get(k) for k in ('name', 'cal', 'protein', 'carbs', 'fat', 'fibre')},
                      'micros_given': len(i.get('nutrients') or {})} for i in enriched],
            'day_kcal_before': round(day_cal), 'day_kcal_after': round(day_cal - (old.get('cal') or 0) + new_cal),
            'message': 'Nothing changed yet. Apply with health_apply only if Mark asked for this change.'}


def preview_delete_food(day: str, item_id: str) -> dict:
    log, old = _logged_item(day, item_id)
    draft = _save_draft('delete_food', {'day': day, 'id': item_id}, removes=_brief(old))
    day_cal = (log.get('totals') or {}).get('cal') or 0
    return {'status': 'preview', 'preview_id': draft['preview_id'], 'day': day, 'removes': _brief(old),
            'day_kcal_before': round(day_cal), 'day_kcal_after': round(day_cal - (old.get('cal') or 0)),
            'message': 'Nothing removed yet. Apply with health_apply only if Mark asked to delete this food.'}


def preview_log_saved(items: list, meal: str, day: str | None = None, at: str | None = None) -> dict:
    """Log saved foods by amount: the hub scales each saved food's numbers, then it is previewed like any food."""
    if not items or len(items) > 30:
        raise HealthError('Give 1-30 saved foods.')
    portions = hub.post('/foods/saved/portion', {'items': items})['items']
    return preview_food(portions, meal, day, at)


def preview_save_food(foods: list, remove: bool = False) -> dict:
    """Add or replace saved foods (same name replaces), or remove them."""
    if not foods or len(foods) > 60:
        raise HealthError('Give 1-60 saved foods.')
    current = {f.get('name', '').strip().lower(): f for f in hub.get('/foods/saved').get('foods') or []}
    rows = []
    for food in foods:
        name = str((food or {}).get('name') or '').strip()
        if not name:
            raise HealthError('A saved food needs a name.')
        if not remove and food.get('cal') is None:
            raise HealthError(f'{name} needs cal.')
        old = current.get(name.lower())
        if remove and not old:
            raise HealthError(f'No saved food is called {name}.')
        rows.append({'name': name, 'action': 'remove' if remove else ('replace' if old else 'add'),
                     'cal': food.get('cal'), 'was_cal': (old or {}).get('cal'), 'basis': food.get('basis', '100g')})
    draft = _save_draft('save_food', {'foods': foods, 'remove': remove})
    return {'status': 'preview', 'preview_id': draft['preview_id'], 'changes': rows,
            'message': 'Nothing saved yet. Apply with health_apply.'}


def preview_log_waist(cm: float, day: str | None = None) -> dict:
    day = day or datetime.now(NZ).date().isoformat()
    date.fromisoformat(day)
    if not 60 <= cm <= 160:
        raise HealthError('Waist must be 60-160 cm.')
    waist = hub.get('/cut').get('waist') or {}
    draft = _save_draft('log_waist', {'cm': round(float(cm), 1), 'date': day})
    return {'status': 'preview', 'preview_id': draft['preview_id'], 'would_log': {'date': day, 'cm': round(float(cm), 1)},
            'previous': waist.get('latest'), 'goal_cm': waist.get('goal'),
            'message': 'Nothing saved yet. Apply with health_apply. A second reading on the same day replaces the first.'}


TARGET_FIELDS = ('kcal', 'protein', 'carbs', 'fat', 'fibre')


def preview_targets(changes: dict) -> dict:
    """Daily food targets (the weight-loss plan's kcal, protein, carbs, fat, fibre). Only the
    fields given change; the rest stay as they are."""
    changes = {k: v for k, v in (changes or {}).items() if v is not None}
    if not changes or set(changes) - set(TARGET_FIELDS):
        raise HealthError('Give one or more of kcal, protein, carbs, fat, fibre.')
    current = hub.get('/targets')['weight_loss']
    fields = {k: float(v) for k, v in changes.items()}
    draft = _save_draft('set_targets', fields)
    return {'status': 'preview', 'preview_id': draft['preview_id'],
            'changes': {k: {'from': current.get(k), 'to': v} for k, v in fields.items()},
            'unchanged': {k: current.get(k) for k in TARGET_FIELDS if k not in fields},
            'message': 'Nothing saved yet. Apply with health_apply only if Mark asked for this target.'}


def apply(preview_id: str, request_id: str) -> dict:
    if not re.fullmatch(r'[a-f0-9]{32}', preview_id or '') or not re.fullmatch(r'[A-Za-z0-9_-]{8,80}', request_id or ''):
        raise HealthError('Use a valid preview_id and an 8–80 character request_id. Reuse both after an uncertain response.')
    path = _dir('previews') / (preview_id + '.json')
    if not path.exists():
        raise HealthError('That preview was not found. Create a fresh preview.')
    draft = json.loads(path.read_text())
    receipt_path = _dir('receipts') / (_hub_id(request_id) + '.json')
    if receipt_path.exists() and json.loads(receipt_path.read_text())['preview_id'] != preview_id:
        raise HealthError('That request_id belongs to a different write. Use a new request_id.')
    if time.time() - draft['created_at'] > PREVIEW_TTL_SECONDS:
        raise HealthError('That preview is more than a day old. Create a fresh preview.')
    hub_id, f = _hub_id(request_id), draft['fields']

    if draft['action'] == 'log_drink':
        current = hub.get('/alcohol', date=f['date'])['day']['drinks']
        if not any(d.get('id') == hub_id for d in current) and _fingerprint(current, hub_id) != draft['fingerprint']:
            raise HealthError("That day's drinks changed after the preview. Nothing saved; preview again.")
        result = hub.post('/alcohol/drink', {**f, 'id': hub_id})
        out = {'status': 'already_applied' if result.get('already_applied') else 'applied',
               'logged': f, 'day': {k: result['day'][k] for k in ('date', 'std', 'broken')},
               'reset': result['reset']}
    elif draft['action'] in ('log_meal', 'log_food'):
        result = hub.post('/food/items', {'day': f['day'], 'meal': f['meal'], 'items': f['items'], 'entry_id': hub_id,
                                          'at': f.get('at')})
        out = {'status': 'already_applied' if result.get('already_applied') else 'applied',
               'day': f['day'], 'meal': f['meal'], 'day_totals': result.get('totals'),
               'day_fibre': (result.get('nutrient_totals') or {}).get('fibre'),
               'zoe': {k: (result.get('zoe') or {}).get(k) for k in ('score', 'plants_week', 'ferments', 'fibre',
                                                                      'processing_score', 'todo')}}
    elif draft['action'] == 'edit_food':
        result = hub.post('/food/replace', {'day': f['day'], 'id': f['id'], 'items': f['items'], 'entry_id': hub_id,
                                            'meal': f.get('meal'), 'at': f.get('at')})
        out = {'status': 'already_applied' if result.get('already_applied') else 'applied',
               'day': f['day'], 'replaced': draft.get('replaces'), 'day_totals': result.get('totals'),
               'day_fibre': (result.get('nutrient_totals') or {}).get('fibre')}
    elif draft['action'] == 'delete_food':
        current = hub.get('/food', date=f['day']).get('items') or []
        if not any(i.get('id') == f['id'] for i in current):
            if receipt_path.exists():
                result, status = {'totals': hub.get('/food', date=f['day']).get('totals')}, 'already_applied'
            else:
                raise HealthError('That food is no longer in the log. Nothing changed.')
        else:
            result, status = hub.post('/food/remove', {'day': f['day'], 'id': f['id']}), 'applied'
        out = {'status': status, 'day': f['day'], 'removed': draft.get('removes'), 'day_totals': result.get('totals')}
    elif draft['action'] == 'save_food':
        if f['remove']:
            result = {'removed': [hub.post('/foods/saved', {'food': food, 'remove': True})['removed']['name']
                                  for food in f['foods']]}
        else:
            result = hub.post('/foods/saved', {'foods': f['foods']})
        out = {'status': 'applied', **result}
    elif draft['action'] == 'log_waist':
        result = hub.post('/cut/waist', {'cm': f['cm'], 'date': f['date']})
        waist = result.get('waist') or {}
        out = {'status': 'applied', 'logged': f, 'latest': waist.get('latest'), 'goal_cm': waist.get('goal')}
    elif draft['action'] == 'set_targets':
        hub.post('/cut/settings', {'settings': f})
        after = hub.get('/targets')
        out = {'status': 'applied', 'set': f, 'daily_macros': after['food']['daily_macros'],
               'weight_loss': {k: after['weight_loss'].get(k) for k in TARGET_FIELDS}}
    else:
        raise HealthError('Unknown preview type.')
    _write(receipt_path, {'preview_id': preview_id, 'request_id': request_id, 'status': out['status'],
                          'applied_at': time.time()})
    out['message'] = 'Saved in the Health Hub; it shows in the app on the next refresh.'
    return out
