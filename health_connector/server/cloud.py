"""Health (cloud): a read-only MCP server for Mark's Oura daily numbers.

Served by the Health Connector add-on beside the writable Health MCP, at its own
endpoint (/read_mcp here, /api/health_cloud_mcp through Home Assistant). It has no
write, delete or sync tools: it only reads the Health Hub's /oura/daily rows.
"""
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

import hub
from hub import HealthError

INSTRUCTIONS = '''Read-only access to Mark's daily Oura recovery numbers, stored by his Health Hub on his always-on Home Assistant. health_daily returns one row per calendar day (Pacific/Auckland, Oura's own day: the morning a night ends), ascending. hrv_ms is Oura's average overnight HRV for the main sleep, measured as RMSSD (hrv_metric "rmssd"); resting_hr_bpm is Oura's lowest heart rate during the main sleep (resting_hr_definition "lowest_sleeping_hr"), not the average sleeping heart rate. sleep_score and readiness are Oura's 0-100 scores; total_sleep_min is total sleep in minutes. Values come only from Oura (source "oura"): a missing value is null, meaning Oura has nothing for that day - never treat it as 0 and never fill it in. updated_at is when the hub last stored that day's Oura values (null for days stored before stamping began). This connector cannot write, delete or trigger a sync.'''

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
