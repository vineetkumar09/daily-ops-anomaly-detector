# Daily Ops Anomaly Detector

A Python tool that reads daily operational metrics, statistically detects anomalies, tracks
what's genuinely new vs. already known, and emails an adaptive HTML report — paired with a
Power BI dashboard for investigation and recommended next actions.

*Simulated dataset (180+ days of daily SaaS operations metrics), built to demonstrate the
kind of monitoring that would have caught a real cost problem earlier — the exact
OpenAI→Gemini API cost migration described in my other projects. Manually triggered
(you run the script); not yet scheduled or connected to live production data.*

## The problem this solves

Nobody has time to manually eyeball a metrics spreadsheet every day looking for something
unusual. By the time a cost spike or revenue drop gets noticed, it's often already been
happening for days.

## How it works

1. **Read** daily metrics (`date`, `daily_active_users`, `revenue`, `api_cost`, `error_rate`,
   `new_signups`) from a CSV
2. **Detect** anomalies using z-scores — how many standard deviations each day's value is
   from that metric's own average. Anything beyond 3 standard deviations, in either
   direction, gets flagged (catches both spikes and crashes with one rule)
3. **Classify severity**: Watch (3-5), Warning (5-8), Critical (8+)
4. **Compare against history**: a persistent log (`anomaly_log.csv`) remembers every
   anomaly ever found. Only genuinely new (date + metric combination) findings trigger an
   alert — re-running on unchanged data won't re-flag the same thing twice
5. **Email** an adaptive HTML report:
   - If something's new: a color-coded table of just the new findings
   - If nothing's new: a clean "all clear" message with historical context (total on
     record, most recent anomaly) — plus the full log attached as a CSV either way
6. **Power BI dashboard**: trend lines, a derived Profit measure, severity breakdown, and a
   slicer-driven recommendation panel — select a metric or date and get a specific
   suggested action (e.g. "Check vendor billing dashboard" for an api_cost spike)

## Real findings from the test dataset

| Date | Metric | Z-Score | Severity |
|---|---|---|---|
| 2026-04-20 | error_rate | 12.57 | Critical |
| 2026-05-25 | api_cost | 12.92 | Critical |
| 2026-06-29 | revenue | -7.53 | Warning |
| 2026-07-24 | new_signups | 12.51 | Critical |
| 2026-08-22 | daily_active_users | -6.60 | Warning |
| 2026-09-01 | revenue | 11.23 | Critical |

**A notable finding while testing:** the September 1st revenue spike cascades directly into
a matching spike in the dashboard's derived `Profit` measure (`Revenue − API Cost`) — a
concrete example of the system revealing a downstream effect from a single raw anomaly,
not just the raw number itself.

## Setup

```bash
pip install -r requirements.txt
```

1. Copy `.env.example` to `.env`
2. Fill in your Gmail address and a [Gmail App Password](https://myaccount.google.com/apppasswords)
   (requires 2-Step Verification enabled first) — **never your real Google password**
3. Run:
```bash
python anomaly_detector.py
```

## Design decisions worth knowing

- **Deduplication happens in Power BI (Power Query), not in the log file itself** — the
  raw `anomaly_log.csv` intentionally keeps every run's full findings (a complete audit
  trail of every time the script ran and what it saw), while the dashboard layer removes
  duplicates for a clean view. This was a deliberate choice to keep the Python side simple
  and keep the log as an honest, complete history.
- **Z-score threshold (3) and severity tiers were chosen, not derived** — a reasonable,
  explainable starting point rather than a tuned/optimized value. In a real production
  system, these would likely be adjusted after seeing real false-positive/negative rates.
- **Manual trigger, not scheduled** — this detects anomalies in whatever data it's given,
  when you run it. It does not currently poll a live database or run on a timer.

## Tech stack

Python (pandas, smtplib, python-dotenv) · Power BI (DAX: `SELECTEDVALUE`, `LOOKUPVALUE`,
`DATATABLE`, calculated measures) · Statistics (z-score anomaly detection)
