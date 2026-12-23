# Known data issues and how they are handled

## 1. Location 8634: timestamps 5 hours late (13 Jul to 2 Nov 2023)

- **What:** from 2023-07-13 17:00 to 2023-11-02 17:00 (Asia/Karachi), every
  8634 reading is stamped 5 hours later than the same reading in 233470.
- **Evidence (found 2026-12-16):**
  - Outside this window, the two feeds are identical on 100% of 13,846 shared hours.
  - Inside it, they agree on only 2.8% of hours as stored, but on **2,119 of 2,122**
    hours once 8634 is compared with 233470 five hours earlier (correlation 0.999).
  - The daily pattern decides which feed is wrong. In other years over the same
    calendar dates, PM2.5 is lowest around 04:00 and peaks around 19:00. Inside
    the window, 233470 matches that pattern (correlation 0.99, peak 19:00), while
    8634 doesn't (correlation −0.18, peak 01:00, which is the normal shape shifted +5 h).
  - At the start of the window, 8634 repeats the 12:00 to 16:00 readings at 17:00 to 21:00.
- **Likely cause:** local time (UTC+5) treated as UTC somewhere upstream.
  This is an inference, not confirmed with the data provider.
- **Handling:** `TIME_CORRECTIONS` in `src/build_hourly.py` moves 8634
  timestamps in this window 5 hours earlier before merging. The raw files are
  untouched. Corrected rows carry the flag `time_corrected_-5h`.

## 2. Location 233470: one value an hour early (14 Jun 2024 01:00)

- 233470 shows 14 at 01:00 and nothing at 02:00. 8634 shows 49 at 01:00 and 14 at 02:00.
- **Handling:** none needed. The merge keeps 8634 when both have a value.

## 3. 8634 daily summaries overstate coverage

- OpenAQ's daily `observedCount` counts hours whose value is empty (for example,
  in Dec 2022, 619 of 720 hourly values are empty, but the days show as complete).
- **Handling:** good days are counted from real hourly values only.

## 4. Timing check: is the 4 am winter low a clock error? (checked 2026-12-16; no)

The winter hour-of-day pattern has its cleanest hour at 04:00–05:00, which is cleaner than
the afternoon. That is unusual, so the clock of the reference monitor was tested
against an independent sensor before the result was accepted.

**Test 1: shift test against a low-cost sensor (Nov 2025 – Feb 2026).**
Location 233470 was compared hour by hour with low-cost sensor 6135304
(Hawanama, Street 8, F-7/3; sensor 14671479; 2,428 hours, 2025-11-18 18:00 to
2026-02-28 23:00 local; about 1,720 overlapping hours). One series was shifted
from −12 to +12 hours, and the correlation was computed at each shift.

| Shift | r (hourly values) | r (within-day only, daily mean removed) |
|---|---|---|
| −12 h | 0.35 | −0.23 |
| −5 h | 0.65 | 0.32 |
| **−1 h** | **0.733** | **0.50** |
| **0 h** | **0.730** | 0.48 |
| +5 h | 0.43 | −0.18 |
| +12 h | 0.38 | −0.28 |

The best fit is −1 h, almost tied with 0 h, so a 5-hour or 12-hour clock error is
ruled out. The 1-hour difference may be a difference in hour labelling (hour-start vs
hour-end) between the networks; at most it moves "4 am" to "3 am". (Added 2026-12-23: OpenAQ's archive files for
these sensors run from 01:00 to 00:00, so their stamps mark the end of the hour, which fits this explanation.)
A second low-cost sensor, 4515644 (AirGradient, F-7; sensor 13137731), fit best at
−12 h but only weakly (r ≤ 0.44), so it is not reliable for timing; it may have its own clock
problem (not verified).

**Test 2: winter hour-of-day pattern for each winter and each source.**
The cleanest hour is 04:00 or 05:00 in every winter from 2019-20 to 2025-26, in
both 8634 and 233470. Each winter's pattern matches the all-years pattern closely
(r = 0.94–1.00), and in 2024-25, when both feeds are complete, the two feeds are
identical. Because 2025-26 is confirmed by an independent sensor and every earlier winter has
the same shape, the earlier timing is consistent too. The low-cost sensor's cleanest
hours are also 05:00–06:00, but it has a midday plateau and no evening peak
(r = 0.37 with the reference pattern); the reason (location, humidity) is not verified.

**Effect of the 2023 correction (issue 1) on this result:** only 35 of the 2,124
corrected hours fall in winter (1–2 Nov 2023), so the correction cannot explain the
4 am low.

- **Handling:** no change to the data. The hour-of-day results stand, with a
  timing uncertainty of about ±1 hour.
- **Reproduce:** the low-cost data is saved under `data/raw/openaq/check/` (git-ignored);
  re-download it from `/v3/sensors/14671479/hours` for 2025-11-01 to 2026-03-01 (+05:00).
