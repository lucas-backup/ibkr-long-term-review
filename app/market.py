"""US equities regular session, NYSE published hours through 2028."""
import datetime as dt
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
# https://www.nyse.com/markets/hours-calendars
HOLIDAYS = {
    dt.date.fromisoformat(f"{year}-{day}")
    for year, days in {
        2025: "12-25",
        2026: "01-01 01-19 02-16 04-03 05-25 06-19 07-03 09-07 11-26 12-25",
        2027: "01-01 01-18 02-15 03-26 05-31 06-18 07-05 09-06 11-25 12-24",
        2028: "01-17 02-21 04-14 05-29 06-19 07-04 09-04 11-23 12-25",
    }.items() for day in days.split()
}
EARLY = {"2026-11-27", "2026-12-24", "2027-11-26", "2028-07-03", "2028-11-24"}
DAY = dt.timedelta(days=1)

def session(day):
    return day.weekday() < 5 and day not in HOLIDAYS

def check_at(day):
    hour = 13 if day.isoformat() in EARLY else 16
    return dt.datetime.combine(day, dt.time(hour, 15), NY)

def target(now):
    local = now.astimezone(NY)
    day = local.date()
    if local < check_at(day):
        day -= DAY
    while not session(day):
        day -= DAY
    return day

def next_check(now, through=None):
    due = target(now)
    day = due + DAY
    while not session(day):
        day += DAY
    regular = check_at(day).astimezone(now.tzinfo)
    if through is None or through < due:
        return min(regular, now + dt.timedelta(minutes=15))
    return regular
