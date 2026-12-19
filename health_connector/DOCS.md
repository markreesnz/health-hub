# Health Connector

Runs the Health MCP tools on the Home Assistant Green, so Claude can read the
Health Hub and log a drink or a meal from any device with the Mac asleep.

## Tools

| Tool | What it does |
|---|---|
| `health_today` | Today's food, ZOE rules (plants, ferments, fibre, processing), drinks and rule flags, 30-day reset |
| `health_range` | Day-by-day summary for a date range (max 92 days) with averages |
| `health_targets` | Food targets, ZOE rules, alcohol rules, reset status, weight goal |
| `health_food_sleep` | Food and drinks vs the next night's Oura numbers (nights with vs without) |
| `health_today_plan` | Today's habits, the slipping one and its recovery action, Zone 2 pace |
| `health_insights` | This week's headline insight and the rest, each with an action |
| `health_training_week` | Strength sessions, Zone 2 minutes and HIIT this week vs targets |
| `health_weekly_review` | The Sunday review: habits by day, Zone 2, weight and HRV/sleep trends, experiment, insight, next week's proposals |
| `health_experiments` | The active experiment and past results with measured effects and verdicts |
| `health_preview_log_drink` → `health_apply` | Log a drink (preview shows the day it lands on and any rules it breaks) |
| `health_preview_log_meal` → `health_apply` | Log a meal (preview shows the parsed items, macros, plants, fibre and processed-food risk) |
| `health_preview_log_food` → `health_apply` | Log food with Claude's own numbers (macros, fibre, micronutrient panel, notes); preview flags the same food logged within 15 minutes |
| `health_saved_foods` | Saved foods with their numbers per 100 g or per serving |
| `health_preview_log_saved_food` → `health_apply` | Log saved foods by grams or servings |
| `health_preview_save_food` → `health_apply` | Add, replace or remove saved foods |
| `health_weight_progress` | Trend, weekly averages, pace and the goal date |
| `health_preview_log_waist` → `health_apply` | Log a waist measurement |
| `health_preview_edit_food` / `health_preview_delete_food` → `health_apply` | Correct one logged food with Claude's numbers, or remove it; preview shows the day's kcal before and after |
| `health_preview_set_targets` → `health_apply` | Change daily food targets (kcal, protein, carbs, fat, fibre); only the ones given change |
| `health_food_log` | One day's food log with nutrients, fibre/micronutrient totals and ZOE status |
| `health_weight` | Daily scale weight (Withings or Apple Health) with time, smoothed trend and latest |

### Health (cloud): read-only

A second endpoint, `/api/health_cloud_mcp`, serves a separate MCP server with
read-only tools only (no writes, deletes or sync triggers): `health_daily` below, plus
`health_weight` and `health_food_log` (the same reads as above).

| Tool | What it does |
|---|---|
| `health_daily(start_date, end_date)` | One row per calendar day (Pacific/Auckland), ascending: `date, hrv_ms, hrv_metric` (`rmssd`), `resting_hr_bpm, resting_hr_definition` (`lowest_sleeping_hr`), `sleep_score, readiness, total_sleep_min, source` (`oura`), `updated_at`. Oura values only; a missing value is null, never 0 or filled in. Defaults to the last 30 days; at most 366 days a call. |

`hrv_ms` is Oura's average overnight HRV (RMSSD) for the main sleep; Apple Health
HRV (SDNN) is never mixed in. `resting_hr_bpm` is Oura's lowest heart rate during
the main sleep. `updated_at` is when the hub last stored that day's Oura values
(null for days synced before Health Hub 1.29.0, until they are re-synced).

## How it is protected

- The add-on publishes **no ports**. It talks to the Health Hub over the
  Supervisor's private network; it holds no Home Assistant token and no API keys
  (food parsing runs in the Health Hub with its own key).
- Claude reaches it only through the bundled `health_mcp` integration at
  `https://<your-id>.ui.nabu.casa/api/health_mcp` (and `/api/health_cloud_mcp` for
  the read-only server), which require a Home Assistant sign-in (OAuth) and an
  **admin** user.
- The integration forwards requests with a random shared secret generated on first
  start (`/data/proxy_secret`); the add-on refuses anything without it.
- Each user gets 60 requests a minute. Every request is logged in this add-on's log
  as one JSON line: user, MCP method/tool, status, time.

## Setup

1. Update **Health Hub** to 1.29.0 or later.
2. Install and start **Health Connector**. The log should say `Health Hub reachable`
   and `integration files installed`.
3. Restart Home Assistant (Settings → System → Restart).
4. Settings → Devices & services → Add integration → **Health connector (MCP)** → Submit.
5. In Claude: Settings → Connectors → Add custom connector
   - Name: `Health Hub (cloud)`
   - URL: `https://<your-id>.ui.nabu.casa/api/health_mcp`
   - Advanced → OAuth Client ID: `https://claude.ai` (secret blank)
   - Connect, and sign in to Home Assistant with an admin account.
6. For the read-only connector, add another custom connector the same way:
   - Name: `Health (cloud)`
   - URL: `https://<your-id>.ui.nabu.casa/api/health_cloud_mcp`
   - Advanced → OAuth Client ID: `https://claude.ai` (secret blank)

## Options

- `health_url`: the Health Hub add-on on the internal network. Default
  `http://44616b96-health-hub:8768` (the same repository prefix as the Finance add-on).
  If the log says it cannot reach the hub, copy the Health Hub's hostname from
  Settings → Add-ons → Health Hub (the "Hostname" shown on its Info tab).
