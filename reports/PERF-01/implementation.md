# PERF-01 implementation

## Blocked: date-only coordinates and range boundaries

Issue #72 requests Analyst clarification. Eligible Performance points can have
an unknown timezone and only a source calendar date, while the brief requires
an upper envelope based on actual-time interpolation. A date alone does not
determine its position relative to a chord or a partial-day range boundary.

Synthetic check:

```bash
python3 -c "from datetime import datetime, timezone; a=datetime(2026,1,1,tzinfo=timezone.utc); b=datetime(2026,2,1,tzinfo=timezone.utc); watt=lambda t: 300-100*(t-a).total_seconds()/(b-a).total_seconds(); print('Jan 16 00:00 hypothetical:',round(watt(datetime(2026,1,16,tzinfo=timezone.utc)),3),'W; Jan 16 23:59 hypothetical:',round(watt(datetime(2026,1,16,23,59,tzinfo=timezone.utc)),3),'W')"
```

The chord is 251.613 W and 248.389 W at those respective hypothetical
instants. A 250 W date-only result could therefore fall below or above it.
This example contains no personal data.

The Analyst must define date-only plotting/interpolation coordinates, the
envelope guarantee, and inclusion at partial-day range boundaries. No
implementation, production action, or source-data mutation has occurred.
Focused tests, full regression, browser checks, and acceptance remain unrun.
