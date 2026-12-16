# When is Islamabad's PM2.5 worst?

**Data:** US Embassy reference monitor, Islamabad (OpenAQ locations 8634 and 233470,
the same instrument), hourly PM2.5 from 23 May 2019 to 16 Feb 2026.
49,856 real hours, 2,037 good days (a good day is a local day with at least 18 real hours).
Produced by `src/analysis_when_worst.py`; tables in `reports/tables/`, charts in `reports/figures/`.

## Answer in one paragraph

The air is worst in **December and January**, at about **105 to 109 µg/m³** on average.
That's roughly 4 times the August low (26) and 7 times the WHO 24-hour guideline (15).
November and February are the next worst. Within a day, PM2.5 is highest around
**7 pm**, and in winter there's a second, almost equally high peak around **8 am**.
The day of the week makes no meaningful difference. Every winter in the record follows
this pattern, and the 60 worst days (above 150 µg/m³) all fall in Nov, Dec or Jan.

## 1. By month

![By month](figures/01_by_month.png)

| Month | Avg (µg/m³) | Range across years | % of days > 35 | % of days > 75 |
|---|---|---|---|---|
| Dec | 109 | 89 – 131 | 99% | 82% |
| Jan | 105 | 78 – 175 | 96% | 72% |
| Nov | 76 | 56 – 98 | 97% | 45% |
| Feb | 68 | 62 – 87 | 95% | 33% |
| Oct | 49 | 32 – 56 | 80% | 10% |
| Mar to Sep | 26 – 38 | 19 – 49 | 21 – 58% | 0 – 1% |

- The cleanest months are **July and August** (monsoon rain), averaging 26 to 28.
- **No month is clean by WHO standards:** 97% of all good days exceed 15 µg/m³.
- 35 is the US EPA 24-hour standard; 62% of all days exceed it.

## 2. By year

![Heatmap](figures/03_year_month_heatmap.png)

| Winter (Nov to Feb) | Avg | Good days |
|---|---|---|
| 2019-20 | 76 | 116 |
| 2020-21 | 81 | 108 |
| 2021-22 | 85 | 64 ⚠️ |
| 2022-23 | 91 | 86 ⚠️ |
| 2023-24 | **110** | 120 |
| 2024-25 | 92 | 120 |
| 2025-26 | 98 | 85 (data ends 16 Feb) |

- Winters look **worse in recent years than in 2019-20**, and Decembers have
  risen from 89 (2020) to 131 (2025). With only 7 winters and uneven coverage,
  that's a *possible* trend, not a proven one. We haven't tested it statistically.
- **January 2024 (175 µg/m³) is the single worst month** and holds 12 of the 15 worst
  days. All its data comes from the AirNow feed (233470), because the StateAir feed
  had nothing that month. The values look genuine: a normal daily pattern, varied values
  and no flags. But this month is backed by **one feed only**.

## 3. By hour of day

![By hour](figures/02_by_hour.png)

| | Worst hour | Cleanest hour | Worst ÷ cleanest |
|---|---|---|---|
| Winter (Nov to Feb) | 19:00 (151) and 08:00 (146) | 04:00 (53) | 2.9× |
| Rest of year | 19:00 (51) | 02:00 (28) | 1.8× |

- The evening peak (6 to 9 pm) and the winter morning peak (7 to 9 am) line up with
  rush hours and with cold, still air near the ground that traps smoke. That
  explanation is the usual one in the literature, not something this data proves.
- Practical meaning: in winter, **early morning before 6 am and early afternoon
  (10 am to 4 pm)** are the relatively better times to be outdoors.

## 4. By day of week

Each day was compared with its own month's average, so the seasons don't distort the result:

| Mon | Tue | Wed | Thu | Fri | Sat | Sun |
|---|---|---|---|---|---|---|
| +0.2 | +2.0 | +0.2 | 0.0 | −1.2 | −0.4 | −0.8 |

All the differences are within about ±2 µg/m³, about the size of their own
uncertainty (±1 to 1.3). **No real weekday or weekend effect.**

## 5. Worst days

- 60 days exceeded 150 µg/m³ (3% of days): 35 in January, 23 in December, 2 in November.
- The worst day on record is **15 Jan 2024, at 256 µg/m³**.
  The next are 12 Jan 2024 (250), 1 Jan 2025 (226) and 21 Dec 2021 (221).
- Full list: `reports/tables/worst_days.csv`.

## Caveats

1. **One monitor, one location** (the Diplomatic Enclave). Other parts of the city,
   such as roadside sites or Rawalpindi, may be worse or follow a different pattern.
2. **Coverage gaps.** Some months have fewer than 15 good days and are left out of
   the monthly figures (grey in the heatmap), notably Nov 2021, Jan 2022 and Feb 2023.
3. **Data corrections applied:** 2,124 hours in Jul to Nov 2023 had their timestamps
   moved 5 hours earlier (see `docs/data_issues.md`). This matters for the hour-of-day results.
4. **Explanations are not proven.** This report shows *when* PM2.5 is high, not
   *why*. Weather data would be needed to test causes.
5. Averages are of daily means. Each calendar month gives every year equal weight.
