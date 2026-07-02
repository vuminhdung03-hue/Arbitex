# UI Registry

Living document. Updated after every component is built. Read this before building any new component — match existing patterns exactly before inventing new ones.

---

## How to Use

Before building any component:

1. Check if a similar component already exists here
2. If yes — match its exact classes
3. If no — build it following ui-rules.md and ui-tokens.md, then add it here

After building any component — update this file with the component name, file path, and exact classes used.

---

## Components

### Navbar

File: `src/components/layout/Navbar.tsx`

| Property           | Class                                                             |
| ------------------ | ----------------------------------------------------------------- |
| Background         | `bg-surface-raised`                                               |
| Border             | `border-b border-default`                                         |
| Height             | `h-12`                                                            |
| Padding            | `px-5`                                                            |
| Logo text          | `text-base font-medium text-text-primary`                         |
| Logo dot           | `w-2 h-2 rounded-full bg-text-success`                            |
| Nav link active    | `text-sm font-medium text-text-accent`                            |
| Nav link inactive  | `text-sm font-medium text-text-secondary hover:text-text-primary` |
| Live indicator     | `text-xs text-text-success`                                       |

---

### StatCard

File: `src/components/dashboard/StatCard.tsx`

| Property     | Class                                                     |
| ------------ | --------------------------------------------------------- |
| Container    | `bg-surface rounded-md p-3`                               |
| Label        | `text-xs uppercase tracking-wider text-text-muted`        |
| Value        | `text-stat font-medium text-text-primary`                 |
| Sub text     | `text-xs text-text-muted mt-1`                            |
| Trend badge  | `text-2xs font-medium px-1.5 py-0.5 rounded-sm bg-arb-bg text-text-arb` |

---

### SignalCard

File: `src/components/signals/SignalCard.tsx`

| Property          | Class                                                              |
| ----------------- | ------------------------------------------------------------------ |
| Container         | `border border-default rounded-md p-3 hover:bg-surface-hover cursor-pointer` |
| Type badge (arb)  | `text-2xs font-medium px-2 py-0.5 rounded-full bg-arb-bg text-text-arb` |
| Type badge (over) | `text-2xs font-medium px-2 py-0.5 rounded-full bg-over-bg text-text-over` |
| Exchange badge    | `text-2xs px-1.5 py-0.5 rounded-sm` + exchange-specific colors    |
| Question text     | `text-sm text-text-primary leading-snug line-clamp-2`             |
| Gap (arb)         | `text-base font-medium text-text-arb font-mono` via `SignalPriceGap` |
| Timestamp         | `text-xs text-text-muted`                                          |

**Pattern notes:**
- Dashboard feed filters to `type=arb` only (`useSignals`)
- `MatchQualityBadge` shown when `match_quality` is set (exact / similar)
- Expand triggers on-demand analysis when `analysis_status === 'unrequested'`

---

### SignalPriceGap

File: `src/components/signals/SignalPriceGap.tsx`

Side-by-side Polymarket vs Kalshi YES prices, gap %, and implied profit. Used in `SignalCard` (collapsed) and `SignalAnalysis` (expanded).

---

### MatchQualityBadge

File: `src/components/common/MatchQualityBadge.tsx`

| Quality  | Class                                            |
| -------- | ------------------------------------------------ |
| exact    | `bg-[#14332a] text-[#34d399]`                    |
| similar  | `bg-[#2a2414] text-[#fbbf24]`                    |
| dubious  | `bg-[#331414] text-[#f87171]` (dropped at ingest)|

---

### ExchangeBadge

File: `src/components/common/ExchangeBadge.tsx`

| Exchange   | Class                                            |
| ---------- | ------------------------------------------------ |
| Polymarket | `text-2xs px-1.5 py-0.5 rounded-sm bg-[#1e2d4a] text-[#60a5fa]` |
| Kalshi     | `text-2xs px-1.5 py-0.5 rounded-sm bg-[#2a1f4a] text-[#a78bfa]` |

---

### Card (base wrapper)

File: `src/components/common/Card.tsx`

| Property  | Class                                      |
| --------- | ------------------------------------------ |
| Container | `bg-surface border border-default rounded-lg p-4` |
| Header    | `flex justify-between items-center mb-3`   |
| Title     | `text-base font-medium text-text-primary`  |
| Meta      | `text-xs text-text-muted`                  |

---

### RunStatusDot

File: `src/components/common/RunStatusDot.tsx`

| Status    | Class                                                          |
| --------- | -------------------------------------------------------------- |
| Completed | `w-1.5 h-1.5 rounded-full bg-text-success`                     |
| Failed    | `w-1.5 h-1.5 rounded-full bg-text-danger`                      |
| Running   | `w-1.5 h-1.5 rounded-full bg-text-over dot-running`            |

---

### PriceChart

File: `src/components/charts/PriceChart.tsx`

| Property         | Value                                         |
| ---------------- | --------------------------------------------- |
| Container height | `h-40` (160px)                                |
| Line color       | `#818cf8` (accent)                            |
| Grid stroke      | `#252d3d` (border-default)                    |
| Axis label color | `#535c6e` (text-muted)                        |
| Y domain         | `[0, 1]` formatted as `${(v*100).toFixed(0)}%` |
| Tooltip bg       | `#1d2333` border `#303a50`                    |

---

### MarketRow (table row)

File: `src/components/markets/MarketRow.tsx`

| Property      | Class                                                  |
| ------------- | ------------------------------------------------------ |
| Row           | `flex justify-between items-center py-2 border-b border-default hover:bg-surface-hover` |
| Question      | `text-sm text-text-primary max-w-xs`                   |
| Exchange col  | `text-xs text-text-secondary`                          |
| Price value   | `text-sm font-medium text-text-primary font-mono`      |
| Gap value     | `text-sm font-medium font-mono` + semantic color class |

---

### EmptyState

File: `src/components/common/EmptyState.tsx`

| Property    | Class                                              |
| ----------- | -------------------------------------------------- |
| Container   | `flex flex-col items-center justify-center py-12 text-center` |
| Icon        | `text-text-muted mb-3` at `fontSize: 32`           |
| Headline    | `text-sm text-text-secondary`                      |
| Sub text    | `text-xs text-text-muted mt-1`                     |

---

### SignalTypeBadge

File: `src/components/common/SignalTypeBadge.tsx`

| Type      | Class                                                              |
| --------- | ------------------------------------------------------------------ |
| ARB       | `text-2xs font-medium px-2 py-0.5 rounded-full bg-arb-bg text-text-arb` |
| OVERROUND | `text-2xs font-medium px-2 py-0.5 rounded-full bg-over-bg text-text-over` |

**Pattern notes:**
SignalTypeBadge and SignalCard both render signal type — always use SignalTypeBadge inside SignalCard, never re-implement the badge inline.

---

### SignalAnalysis

File: `src/components/signals/SignalAnalysis.tsx`

Rendered inside an expanded `SignalCard`. Displays the RAG-generated analysis from `signals.analysis` jsonb.

| Property               | Class                                                              |
| ---------------------- | ------------------------------------------------------------------ |
| Container              | `pt-3 mt-3 border-t border-default flex flex-col gap-3`           |
| Durability badge (durable)  | `text-2xs font-medium px-2 py-0.5 rounded-full bg-arb-bg text-text-arb` |
| Durability badge (noise)    | `text-2xs font-medium px-2 py-0.5 rounded-full bg-over-bg text-text-over` |
| Durability badge (uncertain)| `text-2xs font-medium px-2 py-0.5 rounded-full bg-surface-raised text-text-secondary` |
| Summary text           | `text-sm text-text-primary leading-relaxed`                        |
| Section label          | `text-xs uppercase tracking-wider text-text-muted mb-1`           |
| News item headline     | `text-xs font-medium text-text-primary`                           |
| News item source       | `text-xs text-text-muted`                                         |
| News item relevance    | `text-xs text-text-secondary leading-snug`                        |
| Historical precedent   | `text-xs text-text-secondary leading-snug`                        |
| Confidence score       | `text-xs font-mono text-text-muted`                               |
| Pending skeleton       | `h-3 bg-surface-raised rounded animate-pulse`                     |

**Pattern notes:**
- When `analysis_status === 'unrequested'`, expanding card calls `POST /signals/{id}/analyze` (shows "Analyzing…")
- When `analysis_status === 'pending'` or `'processing'`, poll `GET /signals/{id}` every 2s
- When `analysis_status === 'complete'`, render full analysis panel
- When `analysis_status === 'failed'`, render market details without analysis
- `match_quality` + `equivalence_reason` shown via `MatchQualityRow` + `MatchQualityBadge`
- News context items rendered as a vertical list, each with headline + source on one line, relevance below
- Confidence score rendered as `Confidence: N/10` in mono font, bottom of panel
- Durability badge always renders first, before summary

---

### DurabilityBadge

File: `src/components/common/DurabilityBadge.tsx`

| Value       | Class                                                                  |
| ----------- | ---------------------------------------------------------------------- |
| `durable`   | `text-2xs font-medium px-2 py-0.5 rounded-full bg-arb-bg text-text-arb` |
| `noise`     | `text-2xs font-medium px-2 py-0.5 rounded-full bg-over-bg text-text-over` |
| `uncertain` | `text-2xs font-medium px-2 py-0.5 rounded-full bg-surface-raised text-text-secondary` |

---

### OutcomeTag

File: `src/components/common/OutcomeTag.tsx`

Shown on historical signal cards to communicate how the gap actually resolved.

| Outcome     | Background       | Text                  | Label      |
| ----------- | ---------------- | --------------------- | ---------- |
| `closed`    | `bg-arb-bg`      | `text-text-arb`       | Closed     |
| `narrowed`  | `bg-[#1a3a2a]`   | `text-[#6ee7b7]`      | Narrowed   |
| `persisted` | `bg-over-bg`     | `text-text-over`      | Persisted  |
| `widened`   | `bg-[#450a0a]`   | `text-text-danger`    | Widened    |
| null        | not rendered     | —                     | —          |

```
border-radius: rounded-pill
padding: px-2 py-0.5
font-size: text-2xs
font-weight: font-medium
```

---

### CalibrationChart

File: `src/components/charts/CalibrationChart.tsx`

Horizontal bar chart showing cause classifier accuracy per cause type. Used on Insights page.

| Property         | Value                                                      |
| ---------------- | ---------------------------------------------------------- |
| Chart type       | Recharts `BarChart` with `layout="vertical"`               |
| Bar height       | 20px per bar                                               |
| Bar color        | Green `#34d399` if > 70%, amber `#fbbf24` if 50–70%, red `#f87171` if < 50% |
| X axis domain    | `[0, 1]` formatted as `${(v*100).toFixed(0)}%`            |
| Y axis           | Cause type labels — sentence case                         |
| Grid lines       | Vertical only, `#252d3d`                                   |
| Empty state      | "Not enough data yet — check back after 50+ resolved signals" |

---

### InsightPatternRow (table row on Insights page)

File: `src/components/insights/InsightPatternRow.tsx`

| Property        | Class                                                 |
| --------------- | ----------------------------------------------------- |
| Row             | `flex justify-between items-center py-2 border-b border-default` |
| Category        | `text-sm text-text-primary`                           |
| Sample size     | `text-xs text-text-muted font-mono`                   |
| Metric value    | `text-sm font-medium font-mono` + semantic color      |
| Computed at     | `text-xs text-text-muted`                             |

Metric value color: green if > 0.70, amber if 0.50–0.70, red if < 0.50.

**Pattern notes:** `prompt_rules` and `insights_briefing` pattern types are excluded from the table (shown in AI briefing section instead).

---

### Insights AI Briefing

File: `src/pages/Insights.tsx` (top section)

Weekly GPT summary from `GET /insights/briefing`. Paragraphs split on blank lines. Empty state: "Briefing appears after the weekly pattern job runs with 50+ resolved signals."
