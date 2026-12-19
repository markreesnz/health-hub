"""Health (cloud): a read-only MCP server for Mark's Oura daily numbers, daily weight and food log.

Served by the Health Connector add-on beside the writable Health MCP, at its own
endpoint (/read_mcp here, /api/health_cloud_mcp through Home Assistant). It has no
write, delete or sync tools: it only reads the Health Hub's /oura/daily, /weight/daily and /food.
"""
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

import hub
import reads
from hub import HealthError

INSTRUCTIONS = '''Read-only access to Mark's daily Oura recovery numbers, stored by his Health Hub on his always-on Home Assistant. health_daily returns one row per calendar day (Pacific/Auckland, Oura's own day: the morning a night ends), ascending. hrv_ms is Oura's average overnight HRV for the main sleep, measured as RMSSD (hrv_metric "rmssd"); resting_hr_bpm is Oura's lowest heart rate during the main sleep (resting_hr_definition "lowest_sleeping_hr"), not the average sleeping heart rate. sleep_score and readiness are Oura's 0-100 scores; total_sleep_min is total sleep in minutes. Values come only from Oura (source "oura"): a missing value is null, meaning Oura has nothing for that day - never treat it as 0 and never fill it in. updated_at is when the hub last stored that day's Oura values (null for days stored before stamping began). health_weight returns the hub's daily scale weight (Withings or Apple Health) and its smoothed trend; health_food_log returns one day's food log with nutrients. This connector cannot write, delete or trigger a sync.'''

mcp = FastMCP('Health (cloud)', instructions=INSTRUCTIONS, log_level='ERROR')

READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
Day = Annotated[str, Field(pattern=r'^\d{4}-\d{2}-\d{2}$', description='YYYY-MM-DD')]


@mcp.tool(annotations=READ)
def health_daily(start_date: Day | None = None, end_date: Day | None = None) -> dict:
    """Daily Oura numbers, one row per calendar day (Pacific/Auckland) from start_date to end_date inclusive, ascending: {date, hrv_ms, hrv_metric, resting_hr_bpm, resting_hr_definition, sleep_score, readiness, total_sleep_min, source, updated_at}. Defaults to the last 30 days ending today; at most 366 days per call. Missing values are null, never 0 or interpolated."""
    try:
        return hub.get('/oura/daily', start=start_date, end=end_date)
    except HealthError as error:
        raise ValueError(str(error)) from None


@mcp.tool(annotations=READ)
def health_weight_progress() -> dict:
    """Weight-loss progress: trend weight, weekly average weigh-ins (Mon-Sun, last 8 weeks) with week-on-week change, pace against the plan, kg to go, the date the goal weight is reached at the current pace and on plan, and recent waist readings."""
    try:
        return reads.weight_progress()
    except HealthError as error:
        raise ValueError(str(error)) from None


@mcp.tool(annotations=READ)
def health_weight(start_date: Day | None = None, end_date: Day | None = None) -> dict:
    """Daily scale weight (kg) stored by Health Hub, one row per day (Pacific/Auckland) ascending: {date, weight_kg, source, time, trend_kg}, plus latest. source is Withings or Apple Health; trend_kg is the hub's smoothed trend. Defaults to the last 30 days; at most 366 days. No weigh-in is null, never filled in."""
    try:
        return reads.weight(start_date, end_date)
    except HealthError as error:
        raise ValueError(str(error)) from None


@mcp.tool(annotations=READ)
def health_food_log(date: Day | None = None) -> dict:
    """One day's food log (default today, NZ): items with time, meal, kcal, macros, fibre, nutrients panel, plants, source and notes; totals incl. fibre and micronutrients; targets; ZOE rules status."""
    try:
        return reads.food_log(date)
    except HealthError as error:
        raise ValueError(str(error)) from None
