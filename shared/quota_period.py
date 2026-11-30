"""Prospective local-day rollover shared by agent and server.

A timezone change takes effect for resets at the next midnight in the previous
reset zone. The high-water day never decreases; moving west cannot repeat a day.
Schedule slots, in contrast, use the new zone immediately.
"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo


def midnight_after(instant, zone):
    local = instant.astimezone(ZoneInfo(zone))
    return datetime.combine(local.date() + timedelta(days=1), datetime.min.time(),
                            ZoneInfo(zone)).astimezone(timezone.utc)


def advance(value, instant, zone):
    if value is None:
        return dict(day=instant.astimezone(ZoneInfo(zone)).date().isoformat(),
                    reset_at=midnight_after(instant, zone).isoformat(), zone=zone)
    value = dict(value)
    boundary = datetime.fromisoformat(value['reset_at'])
    if instant >= boundary:
        value['day'] = max(value['day'], instant.astimezone(ZoneInfo(zone)).date().isoformat())
        value['zone'] = zone
        value['reset_at'] = midnight_after(instant, zone).isoformat()
    return value
