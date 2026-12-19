"""Health MCP: read Mark's Health Hub (food, ZOE rules, drinks, rules, weekly review)
and log a drink or a meal through preview → apply.

Runs in the Health Connector add-on on the Home Assistant Green. All data and rules
live in the Health Hub add-on, reached over the Supervisor's private network; see hub.py
and previews.py.
"""
import contextlib
import hmac
import json
import os
import sys
import time
from pathlib import Path
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

import cloud
import hub
import previews
import reads
from hub import HealthError

INSTRUCTIONS = '''Access Mark's Health Hub (hosted on his always-on Home Assistant): today's food log scored against ZOE's rules, drinks logged against his alcohol rules and 30-day reset, date-range summaries with weight/HRV/sleep, his targets, and the Sunday weekly review. Be plain and non-judgemental; report rules kept or broken as facts.
Call health_targets before advising: it is the authoritative list of his food targets (ZOE rules: 30 different plants a week, 3 fermented portions and 30 g fibre a day, minimal medium/high-risk processed food on the ZOE-style processed-food risk scale, a 12-hour eating window; gluten-, dairy- and egg-free, no liver or oysters) and alcohol rules (30-day reset, then dry Mon-Thu, max 2 NZ standard drinks, nothing after 8pm). Use health_food_sleep to answer how food and drink affect his sleep, and say how many nights a comparison rests on. Drink days are "drink", "dry" (confirmed), "unknown" (not logged — never assume dry) or "future". The drinking day rolls over at 05:00.
Food log: Health Hub is Mark's food record (MacroFactor is no longer written to). Log food with health_preview_log_food, giving your own numbers for each food as eaten (staple, label, USDA or MacroFactor history: kcal, macros, fibre and a nutrients panel with the main micronutrients, MacroFactor nutrient names); the hub adds ZOE inputs you leave out. Read a day with health_food_log and daily weight with health_weight. health_preview_log_meal instead lets the hub estimate everything from free text. Saved foods (health_saved_foods) hold label numbers: log them by amount with health_preview_log_saved_food, and save new labels with health_preview_save_food. Progress and the 100 kg date: health_weight_progress; waist: health_preview_log_waist. Correct a logged food with health_preview_edit_food and remove one with health_preview_delete_food (ids from health_food_log). Log alcoholic drinks with health_preview_log_drink, never as food; a finished day with food and no drinks is marked a dry night by the hub.
Writes are preview-then-apply, like the Finance connector: health_preview_log_drink, health_preview_log_food or health_preview_log_meal computes exactly what would be saved and returns a preview_id; health_apply saves it. Only log what Mark asked you to log. Pass a request_id you choose (8-80 characters) and reuse the same preview_id and request_id if a response is uncertain — the write lands once. Check parsed meal portions with Mark when they look off and re-preview instead of applying. Never invent intake or numbers that are not in the data.'''

mcp = FastMCP('Health', instructions=INSTRUCTIONS, log_level='ERROR')

READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
PREVIEW = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=False, openWorldHint=False)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False)
Day = Annotated[str, Field(pattern=r'^\d{4}-\d{2}-\d{2}$', description='YYYY-MM-DD')]


def _wrap(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except HealthError as error:
        raise ValueError(str(error)) from None


@mcp.tool(annotations=READ)
def health_today() -> dict:
    """Today's food log (items with macros, plants, fibre, ferments and processed-food risk), totals vs targets, the ZOE day score and gaps, and the drinking day's drinks, rule flags, week and 30-day reset status."""
    return _wrap(hub.get, '/today')


@mcp.tool(annotations=READ)
def health_range(start: Day, end: Day) -> dict:
    """Day-by-day summary for start..end inclusive (max 92 days): food logged, macros, ZOE day score, plants this week, fibre, ferments, processing score and processed items, drink status and standard drinks, rules broken, weight, HRV, sleep, resting HR, sleep score, hours after bed that heart rate bottomed out, HRV recovery and time to fall asleep; plus averages."""
    return _wrap(hub.get, '/summary/range', start=start, end=end)


@mcp.tool(annotations=READ)
def health_targets() -> dict:
    """Current food targets, ZOE rules, alcohol rules (with the full guideline list), 30-day reset status and weight goal."""
    return _wrap(hub.get, '/targets')


@mcp.tool(annotations=READ)
def health_weekly_review(week_ending: Day | None = None) -> dict:
    """The Sunday review for the Mon–Sun week containing week_ending (default: the week just ending on Sunday, otherwise the last complete week): each habit's day-by-day status and total, Zone 2 minutes vs target, the 7-day smoothed weight trend and weekly HRV / sleep score, the experiment (progress or result), the week's insight, and next week's proposed actions with their status (proposed / accepted / skipped). Mark accepts or edits proposals in the app."""
    return _wrap(hub.get, '/review', date=week_ending, via='claude')   # Claude reading it isn't Mark seeing it


@mcp.tool(annotations=READ)
def health_experiments() -> dict:
    """His experiments: the active one (one at a time; day, adherence, daily status, and the running before/after against the 4 weeks before it), finished ones with adherence, measured effect on HRV, resting HR, deep sleep, sleep efficiency and weight trend, and a plain-English verdict, plus suggested next experiments. Report verdicts as measured; don't overstate low-adherence or low-confidence results."""
    return _wrap(hub.get, '/experiments')


@mcp.tool(annotations=READ)
def health_food_sleep(days: Annotated[int, Field(ge=7, le=365)] = 90) -> dict:
    """How each evening's food and drinks line up with the next night's Oura numbers over the last `days`: for drinks, late meals, carbs over target, calories over target, medium/high-risk processed food and 30 g+ fibre, the average sleep score, HRV, lowest heart rate, how many hours after bed heart rate bottomed out, HRV recovery (second half of the night vs first), time to fall asleep and deep sleep, on nights with vs without. "enough" is false under 3 nights each way; treat small samples as hints, not findings. Also last night's heart-rate low and HRV recovery."""
    return _wrap(hub.get, '/insights/food-sleep', days=days)


@mcp.tool(annotations=READ)
def health_insights() -> dict:
    """Ranked insights from his own data: each evening's behaviour (drinks, late meal, heavy or high-carb day, processed food, low fibre, Zone 2/HIIT/strength day, late bedtime) against the next night's HRV, lowest heart rate, deep sleep, sleep efficiency, sleep score and heart-rate-low timing. Only effects with 8+ nights on each side, a clear effect size, 90%+ confidence and a specific action are included. `headline` is this week's one insight (it isn't repeated in later weeks unless it materially changes); `others` are the rest, ranked. Lead with the action."""
    return _wrap(hub.get, '/insights/ranked')


@mcp.tool(annotations=READ)
def health_today_plan() -> dict:
    """What the app's Today screen says: readiness, the one thing that matters today, each active habit's status this week (Zone 2, Eat clean, No alcohol and any others), which habit is slipping most and its recovery action, Zone 2 pace (minutes, days left, minutes/day needed, 4-week adherence), and the evening questions still open."""
    return _wrap(hub.get, '/today/plan')


@mcp.tool(annotations=READ)
def health_training_week(date: Day | None = None) -> dict:
    """Training compliance for the Mon–Sun week containing `date` (default this week): strength sessions, Zone 2 minutes (time with heart rate in his Zone 2 range) and HIIT sessions against his weekly targets, each session with its source (Apple, Oura or logged by hand), plus the previous 8 weeks. Strength sessions are counted, not planned."""
    return _wrap(hub.get, '/training', date=date)


@mcp.tool(annotations=PREVIEW)
def health_preview_log_drink(
    time: Annotated[str | None, Field(pattern=r'^([01]\d|2[0-3]):[0-5]\d$', description='HH:MM, 24-hour, NZ time; default now')] = None,
    date: Annotated[Day | None, Field(description='Drinking day; default inferred from the time (before 05:00 = the night before)')] = None,
    standard_drinks: Annotated[float | None, Field(ge=0, le=10, description='NZ standard drinks; default by kind (wine 150 ml = 1.5)')] = None,
    kind: str = 'wine',
    note: Annotated[str | None, Field(max_length=200)] = None,
) -> dict:
    """Preview logging one drink: shows the day it lands on, the day's and week's totals after it, and any rules it breaks. Nothing is saved until health_apply."""
    return _wrap(previews.preview_drink, time, date, standard_drinks, kind, note)


@mcp.tool(annotations=PREVIEW)
def health_preview_log_meal(
    text: Annotated[str, Field(min_length=1, max_length=1000, description='What was eaten, comma-separated foods with portions, e.g. "200g salmon, 2 cups kale, 1 cup roast beetroot"')],
    meal: Literal['breakfast', 'lunch', 'dinner', 'snack'],
    date: Day | None = None,
    time_eaten: Annotated[str | None, Field(pattern=r'^([01]\d|2[0-3]):[0-5]\d$', description='HH:MM NZ time; default now when logging for today. Ask if Mark is logging an earlier meal.')] = None,
) -> dict:
    """Preview logging a meal: parses the text into items with macros, plants, fibre, ferments and processed-food risk. Nothing is saved until health_apply. The time eaten feeds the last-meal-before-bed gap."""
    return _wrap(previews.preview_meal, text, meal, date, time_eaten)


class FoodItem(BaseModel):
    """One food as eaten. All numbers are TOTALS for the portion eaten, not per 100 g."""
    name: Annotated[str, Field(min_length=1, max_length=200, description='As it should read in the log, with the amount, e.g. "Regal cold smoked salmon (100 g)"')]
    cal: Annotated[float, Field(ge=0, le=5000, description='kcal')]
    protein: Annotated[float, Field(ge=0, le=500, description='g')]
    carbs: Annotated[float, Field(ge=0, le=1000, description='g')]
    fat: Annotated[float, Field(ge=0, le=500, description='g')]
    fibre: Annotated[float, Field(ge=0, le=200, description='g')]
    grams: Annotated[float | None, Field(gt=0, le=5000, description='Portion weight, g')] = None
    sugar: Annotated[float | None, Field(ge=0, le=1000, description='g')] = None
    sodium_mg: Annotated[float | None, Field(ge=0, le=50000)] = None
    nutrients: Annotated[dict[str, float] | None, Field(description='Full panel for the portion, MacroFactor names and units (e.g. saturatedFat g, potassium mg, calcium mg, iron mg, magnesium mg, zinc mg, vitaminC mg, vitaminD mcg, vitaminB12 mcg, folate mcg, vitaminA mcg); paste get_food_nutrients / a staple\'s panel scaled to the portion')] = None
    plants: Annotated[list[str] | None, Field(description='Distinct plant species in it (veg, fruit, legumes, nuts, seeds, wholegrains); [] for none. Leave out to let the hub work it out')] = None
    fermented: Annotated[float | None, Field(ge=0, le=10, description='Fermented portions with live cultures (sauerkraut 40 g = 1); leave out to let the hub decide')] = None
    notes: Annotated[str | None, Field(max_length=500, description='Where the numbers came from (staple name, label, USDA id) and any guess, e.g. "salsa 30 g guessed"')] = None


@mcp.tool(annotations=PREVIEW)
def health_preview_log_food(
    items: Annotated[list[FoodItem], Field(min_length=1, max_length=30)],
    meal: Literal['breakfast', 'lunch', 'dinner', 'snack'],
    date: Day | None = None,
    time_eaten: Annotated[str | None, Field(pattern=r'^([01]\d|2[0-3]):[0-5]\d$', description='HH:MM NZ time eaten; default now when logging for today. Can backdate.')] = None,
) -> dict:
    """Preview logging food into Health Hub with YOUR numbers (no estimating by the hub): one item per food, or one item for a recipe with its totals. The hub keeps every number you give and only fills missing ZOE inputs (plants, fermented, processing). possible_duplicates lists a food with the same name already logged within 15 minutes. Nothing is saved until health_apply."""
    return _wrap(previews.preview_food, [i.model_dump(exclude_none=True) for i in items], meal, date, time_eaten)


class SavedPortion(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=120, description='Saved food name (or a clear part of it)')]
    amount: Annotated[float, Field(gt=0, le=5000)]
    unit: Literal['g', 'serving'] = 'g'


class SavedFood(BaseModel):
    """A food's numbers kept once, per 100 g or per serving (label first, else USDA)."""
    name: Annotated[str, Field(min_length=1, max_length=120)]
    basis: Literal['100g', 'serving'] = '100g'
    serving_g: Annotated[float | None, Field(gt=0, le=5000, description='Grams in one serving, if known')] = None
    serving_label: Annotated[str | None, Field(max_length=60, description='e.g. "slice", "plate"')] = None
    cal: Annotated[float, Field(ge=0, le=10000)]
    protein: Annotated[float | None, Field(ge=0, le=1000)] = None
    carbs: Annotated[float | None, Field(ge=0, le=1000)] = None
    fat: Annotated[float | None, Field(ge=0, le=1000)] = None
    fibre: Annotated[float | None, Field(ge=0, le=500)] = None
    sugar: Annotated[float | None, Field(ge=0, le=1000)] = None
    sodium_mg: Annotated[float | None, Field(ge=0, le=100000)] = None
    fermented: Annotated[float | None, Field(ge=0, le=10, description='ZOE fermented portions per basis')] = None
    nutrients: Annotated[dict[str, float] | None, Field(description='Micronutrients per basis, MacroFactor names')] = None
    plants: Annotated[list[str] | None, Field(max_length=40)] = None
    notes: Annotated[str | None, Field(max_length=500, description='Where the numbers came from')] = None


@mcp.tool(annotations=READ)
def health_saved_foods(query: Annotated[str | None, Field(max_length=120)] = None) -> dict:
    """Mark's saved foods (label or reference numbers per 100 g or per serving), optionally filtered by name. Check here first when logging a food he eats often."""
    return _wrap(reads.saved_foods, query)


@mcp.tool(annotations=PREVIEW)
def health_preview_log_saved_food(
    items: Annotated[list[SavedPortion], Field(min_length=1, max_length=30)],
    meal: Literal['breakfast', 'lunch', 'dinner', 'snack'],
    date: Day | None = None,
    time_eaten: Annotated[str | None, Field(pattern=r'^([01]\d|2[0-3]):[0-5]\d$', description='HH:MM NZ time; default now when logging for today')] = None,
) -> dict:
    """Preview logging saved foods by amount (grams or servings); the hub scales the saved numbers, micronutrients included. Same duplicate check as health_preview_log_food. Nothing is saved until health_apply."""
    return _wrap(previews.preview_log_saved, [i.model_dump() for i in items], meal, date, time_eaten)


@mcp.tool(annotations=PREVIEW)
def health_preview_save_food(foods: Annotated[list[SavedFood], Field(min_length=1, max_length=60)], remove: bool = False) -> dict:
    """Preview adding or replacing saved foods (same name replaces), or removing them with remove=true. Save label numbers whenever Mark shows a label. Nothing changes until health_apply."""
    return _wrap(previews.preview_save_food, [f.model_dump(exclude_none=True) for f in foods], remove)


@mcp.tool(annotations=READ)
def health_weight_progress() -> dict:
    """Weight-loss progress: trend weight, weekly average weigh-ins (Mon-Sun, last 8 weeks) with week-on-week change, pace against the plan, kg to go, the date 100 kg is reached at the current pace and on plan, and recent waist readings."""
    return _wrap(reads.weight_progress)


@mcp.tool(annotations=PREVIEW)
def health_preview_log_waist(
    cm: Annotated[float, Field(ge=60, le=160)],
    date: Day | None = None,
) -> dict:
    """Preview logging a waist measurement (cm) to the weight-loss plan; default today. Nothing is saved until health_apply."""
    return _wrap(previews.preview_log_waist, cm, date)


@mcp.tool(annotations=PREVIEW)
def health_preview_edit_food(
    date: Day,
    item_id: Annotated[str, Field(pattern=r'^[A-Za-z0-9]{4,32}$', description='The food\'s id from health_food_log')],
    items: Annotated[list[FoodItem], Field(min_length=1, max_length=30, description='What the food should be instead, with YOUR numbers; several items to split it')],
    meal: Literal['breakfast', 'lunch', 'dinner', 'snack'] | None = None,
    time_eaten: Annotated[str | None, Field(pattern=r'^([01]\d|2[0-3]):[0-5]\d$', description='HH:MM; default keeps the old time')] = None,
) -> dict:
    """Preview correcting one logged food: it is replaced by the items given (same place, meal and time unless given). Use it to fix numbers, add micronutrients or split a recipe into its parts. Shows the day's kcal before and after. Nothing changes until health_apply."""
    return _wrap(previews.preview_edit_food, date, item_id, [i.model_dump(exclude_none=True) for i in items], meal, time_eaten)


@mcp.tool(annotations=PREVIEW)
def health_preview_delete_food(
    date: Day,
    item_id: Annotated[str, Field(pattern=r'^[A-Za-z0-9]{4,32}$', description='The food\'s id from health_food_log')],
) -> dict:
    """Preview deleting one logged food (for a duplicate or something not eaten). Shows the day's kcal before and after. Nothing is removed until health_apply; only delete what Mark asked to delete."""
    return _wrap(previews.preview_delete_food, date, item_id)


@mcp.tool(annotations=READ)
def health_food_log(date: Day | None = None) -> dict:
    """One day's food log (default today, NZ): every item with time, meal, kcal, macros, fibre, nutrients panel, plants, source (claude / app / macrofactor) and notes; day totals, fibre/sodium/micronutrient totals, targets, ZOE rules status and the eating window."""
    return _wrap(reads.food_log, date)


@mcp.tool(annotations=READ)
def health_weight(start_date: Day | None = None, end_date: Day | None = None) -> dict:
    """Daily scale weight (kg) stored by Health Hub, one row per day ascending, with source (Withings or Apple Health) and time, plus the hub's smoothed trend weight and the latest reading. Defaults to the last 30 days; at most 366 days. A day with no weigh-in is null."""
    return _wrap(reads.weight, start_date, end_date)


@mcp.tool(annotations=PREVIEW)
def health_preview_set_targets(
    kcal: Annotated[float | None, Field(ge=1000, le=5000, description='Daily calorie target')] = None,
    protein: Annotated[float | None, Field(ge=0, le=400, description='Daily protein target, g')] = None,
    carbs: Annotated[float | None, Field(ge=0, le=600, description='Daily carb ceiling, g')] = None,
    fat: Annotated[float | None, Field(ge=0, le=300, description='Daily fat target, g')] = None,
    fibre: Annotated[float | None, Field(ge=0, le=100, description='Daily fibre target, g')] = None,
) -> dict:
    """Preview changing Mark's daily food targets (the ones the food log and weight-loss plan score against). Only the targets given change. Nothing is saved until health_apply; only change a target Mark asked to change."""
    return _wrap(previews.preview_targets, {'kcal': kcal, 'protein': protein, 'carbs': carbs, 'fat': fat, 'fibre': fibre})


@mcp.tool(annotations=WRITE)
def health_apply(preview_id: str, request_id: Annotated[str, Field(pattern=r'^[A-Za-z0-9_-]{8,80}$')]) -> dict:
    """Save a previewed drink, food, meal, food edit or delete, saved food, waist reading or target change. Choose a request_id and reuse the same preview_id and request_id when retrying; the write lands once. A drink preview is refused if that day's drinks changed since — preview again."""
    return _wrap(previews.apply, preview_id, request_id)


def _log(**fields) -> None:
    print(json.dumps({'ts': time.strftime('%Y-%m-%dT%H:%M:%S%z'), **fields}), flush=True)


def _rpc_summary(body: bytes) -> str:
    try:
        message = json.loads(body)
    except ValueError:
        return ''
    items = message if isinstance(message, list) else [message]
    names = []
    for item in items:
        if not isinstance(item, dict):
            continue
        method = item.get('method', '')
        if method == 'tools/call':
            method += ':' + str((item.get('params') or {}).get('name', ''))
        names.append(method)
    return ','.join(names)


def http_app():
    """Streamable HTTP app for the Home Assistant add-on.

    Only the companion health_mcp integration (Home Assistant sign-in, admin
    only) can reach it: every request must carry the shared secret the add-on
    generated at first start. Routes: /mcp (Health MCP, reads and previewed
    writes), /read_mcp (Health (cloud), read-only), /healthz. Each request is
    logged with the Home Assistant user it came from.
    """
    secret = Path(os.environ.get('HEALTH_PROXY_SECRET_FILE', '/data/proxy_secret')).read_text().strip()
    if len(secret) < 32:
        raise SystemExit('Proxy secret missing or too short.')
    inner = mcp.streamable_http_app()
    read_inner = cloud.mcp.streamable_http_app()     # serves /mcp inside its own app

    async def lifespan(receive, send):
        """Both MCP servers keep a session manager running for the app's lifetime."""
        async with contextlib.AsyncExitStack() as stack:
            await stack.enter_async_context(mcp.session_manager.run())
            await stack.enter_async_context(cloud.mcp.session_manager.run())
            while True:
                message = await receive()
                if message['type'] == 'lifespan.startup':
                    await send({'type': 'lifespan.startup.complete'})
                elif message['type'] == 'lifespan.shutdown':
                    await send({'type': 'lifespan.shutdown.complete'})
                    return

    async def respond(send, status, body):
        await send({'type': 'http.response.start', 'status': status, 'headers': [(b'content-type', b'application/json')]})
        await send({'type': 'http.response.body', 'body': body})

    async def app(scope, receive, send):
        if scope['type'] == 'lifespan':
            return await lifespan(receive, send)
        if scope['type'] != 'http':
            return await inner(scope, receive, send)
        path = scope.get('path', '')
        if path == '/healthz':
            return await respond(send, 200, b'{"ok":true}')
        headers = dict(scope.get('headers') or [])
        user = headers.get(b'x-health-user', b'').decode('latin-1')[:64]
        started = time.monotonic()
        if not hmac.compare_digest(headers.get(b'x-health-proxy-secret', b'').decode('latin-1'), secret):
            _log(event='refused', path=path, reason='missing or wrong proxy secret')
            return await respond(send, 403, b'{"error":"forbidden"}')

        # Buffer the body once so the JSON-RPC method can be logged, then replay it.
        chunks = []
        while True:
            message = await receive()
            chunks.append(message.get('body', b''))
            if not message.get('more_body'):
                break
        body = b''.join(chunks)
        replayed = False

        async def replay():
            nonlocal replayed
            if not replayed:
                replayed = True
                return {'type': 'http.request', 'body': body, 'more_body': False}
            return await receive()

        status_box = {}

        async def capture(message):
            if message['type'] == 'http.response.start':
                status_box['status'] = message['status']
            await send(message)

        target, endpoint = inner, 'health'
        if path == '/read_mcp' or path.startswith('/read_mcp/'):   # Health (cloud): read-only tools only
            rest = path[len('/read_mcp'):]
            scope = {**scope, 'path': '/mcp' + rest, 'raw_path': ('/mcp' + rest).encode()}
            target, endpoint = read_inner, 'health_cloud'
        await target(scope, replay, capture)
        _log(event='mcp', endpoint=endpoint, user=user, method=scope['method'], rpc=_rpc_summary(body),
             status=status_box.get('status'), ms=round((time.monotonic() - started) * 1000))
    return app


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'http':
        import uvicorn
        from mcp.server.transport_security import TransportSecuritySettings
        for server in (mcp, cloud.mcp):
            server.settings.stateless_http = True
            server.settings.json_response = True
            server.settings.transport_security = TransportSecuritySettings(enable_dns_rebinding_protection=False)
        uvicorn.run(http_app(), host='0.0.0.0', port=int(os.environ.get('HEALTH_MCP_PORT', '8099')),
                    log_level='warning', proxy_headers=False, server_header=False)
    else:
        mcp.run()
