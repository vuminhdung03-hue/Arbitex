# UI Rules

Concise rules for building Arbitex UI. These rules cover the most important patterns and constraints to keep the UI consistent without over-specifying every detail.

---

## Aesthetic

Dark terminal-adjacent dashboard. Dense, data-forward, no decoration. Every pixel earns its place. If an element doesn't communicate data, remove it. Think Bloomberg terminal, not consumer fintech.

---

## Font

Import Inter via Google Fonts in `index.html`. Import JetBrains Mono for all numeric price and percentage values.

```html
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
```

Apply Inter as the default body font in `index.css`. Never use system fonts as the primary font.

---

## Layout

- Page background: `bg-page` (`#0f1117`)
- Page max-width: 1440px, centered, `px-6 py-5`
- Gap between page sections: `gap-5` (20px)
- Gap between cards in a grid: `gap-4` (16px)
- Navbar: fixed height 48px, full width, `bg-surface-raised`, `border-b border-default`
- All pages use top navbar only — no sidebar

---

## Navbar

Three nav items: Dashboard, Markets, History.

- Active item: `text-text-accent font-medium text-sm`
- Inactive item: `text-text-secondary font-medium text-sm hover:text-text-primary`
- No underline on active — color change only
- Live indicator: green dot + "Live — Ns ago" in top right, updates every second
- Logo: "Arbitex" in `font-medium`, preceded by a 8px green dot (`bg-text-success rounded-full`)

---

## Cards

Every content section lives in a card.

```
background: bg-surface
border: 1px solid border-default
border-radius: rounded-lg (12px)
padding: p-4 or p-5
```

No box shadows — depth through background color contrast only. Never use colored card backgrounds — semantic color goes inside cards via badges, text, and dots.

---

## Typography Hierarchy

Four levels used consistently:

**Card titles / section headings**
```
text-base font-medium text-text-primary
```

**Body / row text / signal questions**
```
text-sm text-text-primary
line-height: 1.5
```

**Labels / column headers / secondary content**
```
text-sm text-text-secondary
```

**Timestamps / muted helper text**
```
text-xs text-text-muted
```

**Stat numbers** (dashboard cards only)
```
text-stat font-medium text-text-primary (28px)
```

**Stat labels**
```
text-xs uppercase tracking-wider text-text-muted
```

---

## Signal Cards

The primary data unit. Each signal is a bordered card within the signals feed.

```
border: 1px solid border-default
border-radius: rounded-md
padding: p-3
hover: bg-surface-hover cursor-pointer
```

Structure (top to bottom):
1. Type badge + exchange badges row
2. Market question (1-2 lines max, truncate beyond)
3. Bottom row: gap/profit percentage left, timestamp right

Never show raw market IDs or slugs — always the human readable question.

---

## Badges

**Signal type badges** — pill shape
```
border-radius: rounded-pill
padding: px-2 py-0.5
font-size: text-2xs
font-weight: font-medium
```
ARB: `bg-arb-bg text-text-arb`
OVERROUND: `bg-over-bg text-text-over`

**Exchange badges** — slight radius
```
border-radius: rounded-sm (4px)
padding: px-1.5 py-0.5
font-size: text-2xs
```
Polymarket: `bg-[#1e2d4a] text-[#60a5fa]`
Kalshi: `bg-[#2a1f4a] text-[#a78bfa]`

**Stat trend badges** — appear below stat number
```
border-radius: rounded-sm (4px)
padding: px-1.5 py-0.5
font-size: text-2xs font-medium
background: bg-arb-bg
text: text-text-arb
```

---

## Tables (Markets + History Pages)

- No alternating row colors — dark rows only, separated by `border-b border-default`
- Column headers: `text-2xs font-medium uppercase tracking-widest text-text-secondary`
- Row text: `text-sm text-text-primary`
- Price values: `text-sm font-medium text-text-primary font-mono`
- Hover: `hover:bg-surface-hover`
- No outer border on table itself — only row dividers

---

## Price Values

All price and percentage values must use `font-mono`. This applies to:
- YES/NO prices in market tables
- Gap percentages in signal cards
- Implied profit in signal cards
- Price values on the market detail chart

---

## Gap Percentage Color

Gap value color is always semantic — never neutral:
- ARB gap: `text-text-arb` (green)
- OVERROUND gap: `text-text-over` (amber)
- Negative or near-zero: `text-text-muted`

---

## Charts (Recharts)

All charts use Recharts. Base configuration:

```tsx
// Always wrap in ResponsiveContainer
<ResponsiveContainer width="100%" height={160}>

// Grid lines
<CartesianGrid strokeDasharray="3 3" stroke="#252d3d" vertical={false} />

// Axis styling
<XAxis tick={{ fill: "#535c6e", fontSize: 11 }} axisLine={false} tickLine={false} />
<YAxis tick={{ fill: "#535c6e", fontSize: 11 }} axisLine={false} tickLine={false} />

// Tooltip
<Tooltip
  contentStyle={{ background: "#1d2333", border: "1px solid #303a50", borderRadius: "6px" }}
  labelStyle={{ color: "#8892a4", fontSize: 11 }}
  itemStyle={{ color: "#e8eaf0", fontSize: 12 }}
/>
```

**Price history line chart:**
- Line color: `#818cf8` (accent), strokeWidth 2, no dots on dense data
- Y axis domain: `[0, 1]`, formatted as `${(v * 100).toFixed(0)}%`

**Signal volume bar chart:**
- Bar fill: `#818cf8`, borderRadius top 3px
- Y axis: integer signal count

**Gap trend line chart:**
- Line color: `#34d399` (arb green), strokeWidth 2

---

## Run Status Indicators

Ingestion run status dots communicate health at a glance:
- Completed: 6px green dot (`bg-text-success rounded-full`)
- Failed: 6px red dot (`bg-text-danger rounded-full`)
- Running: 6px amber dot (`bg-text-over rounded-full`) with subtle pulse animation

```css
@keyframes pulse-dot {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.4; }
}
.dot-running { animation: pulse-dot 1.2s ease-in-out infinite; }
```

---

## Empty States

Every section that can be empty must have an empty state.

```tsx
<div className="flex flex-col items-center justify-center py-12 text-center">
  <i className="ti ti-radar text-text-muted mb-3" style={{ fontSize: 32 }} />
  <p className="text-sm text-text-secondary">No signals detected</p>
  <p className="text-xs text-text-muted mt-1">Next ingestion in 23s</p>
</div>
```

---

## WebSocket Connection State

Always show connection state in the navbar:
- Connected: `● Live — Ns ago` in `text-text-success text-xs`
- Disconnected: `○ Reconnecting...` in `text-text-muted text-xs` with subtle blink
- Update the "N seconds ago" counter every second with a `setInterval`

---

## Loading States

Use skeleton loaders — never spinners for data tables or card content.

```tsx
<div className="h-4 bg-surface-raised rounded animate-pulse w-3/4" />
```

Pulse animation is Tailwind's built-in `animate-pulse`. Background is `bg-surface-raised` — slightly lighter than card background.

---

## Do Nots

- Never use box shadows — contrast only
- Never use gradients of any kind
- Never use colored card backgrounds — color goes inside cards only
- Never use more than one font weight per UI element (400 or 500 only)
- Never show raw error messages — always human readable text
- Never use Tailwind's built-in color scale classes directly
- Never render prices in the default sans font — always `font-mono`
- Never add light mode styles — this is a dark-only dashboard
- Never use `position: fixed` for content — use normal document flow
- Never truncate market questions below 2 lines before truncating — questions need context

---

## Signal Analysis Panel

The analysis panel lives inside an expanded `SignalCard`. It is always below the signal's core data, separated by a top border.

**Expand/collapse behavior:**
- Default state: collapsed — signal card shows type badge, question, gap, timestamp only
- Clicking anywhere on the card expands the analysis panel
- Expanded state: card grows in height, analysis panel fades in
- Use a simple `useState` boolean — no animation library needed
- Chevron icon (`ti-chevron-down`, rotates 180deg when open) in top-right corner indicates expand state

**Three render states based on `analysis_status`:**

```
pending  → show 3 skeleton lines (animate-pulse, bg-surface-raised, varying widths)
complete → show full analysis panel
failed   → show single line: "Analysis unavailable" in text-xs text-text-muted
```

Never show a spinner — always skeleton for pending state.

**Analysis panel layout (top to bottom):**
1. Durability badge — `DurabilityBadge` component
2. Summary — one paragraph, `text-sm text-text-primary`
3. "News context" section label + list of up to 5 news items
4. "Historical precedent" section label + one paragraph
5. Confidence score — `Confidence: N/10` bottom right, `font-mono text-xs text-text-muted`

**News item layout:**
```
[Headline]          [Source · time ago]
[Relevance blurb — one line, truncate if needed]
```
Separated by `border-b border-default` between items. No bullets.

---

## WebSocket Status Indicator Updates

Two additional message types from the WebSocket now exist:
- `signal_new` — new signal, `analysis_status` is `'pending'`
- `signal_analyzed` — analysis complete for existing signal

When `signal_analyzed` arrives, find the signal in local state by ID and update its `analysis` and `analysis_status` fields. Do not re-render the whole list — update the single card in place.

```typescript
// hooks/useWebSocket.ts pattern
case "signal_new":
  setSignals(prev => [msg.data, ...prev]);
  break;
case "signal_analyzed":
  setSignals(prev =>
    prev.map(s => s.id === msg.data.id ? { ...s, ...msg.data } : s)
  );
  break;
```

If a card is currently expanded and `signal_analyzed` arrives for it, the analysis panel should populate smoothly — the skeleton lines should be replaced by real content without collapsing the card.

---

## Do Nots (additions)

- Never show a loading spinner for analysis — always use skeleton lines
- Never color-code confidence score — always render neutral `text-text-muted`
- Never expand all signal cards by default — collapsed is the default state
- Never truncate the summary paragraph — it is short by design (1-2 sentences from LLM)
- Never show raw JSON from `signals.analysis` — always render the structured panel
- Never re-render the full signal list when a single analysis arrives — update in place

---

## Insights Page

Three sections stacked vertically. No tabs — show all content.

**Pattern Library section:**
- Card with title "Pattern library"
- Table: category, durability rate, sample size, computed at
- Empty state: "Patterns appear after 50+ signals resolve — check back in a few days"
- Metric values colored by threshold: green > 70%, amber 50–70%, red < 50%

**Cause Calibration section:**
- Card with title "Cause classifier accuracy"
- `CalibrationChart` — horizontal bar chart, one bar per cause type
- Below chart: caption text in `text-xs text-text-muted` explaining what accuracy means: "How often the classified cause matched the actual observed outcome"
- Empty state: "Not enough resolved signals yet"

**System Health section:**
- Card with title "Pipeline health"
- Table: run_type, last status dot, last run time, counts
- One row per run_type: markets / news / outcomes / resolutions / patterns
- Failed status shows `text-text-danger` for the entire row

**Rules:**
- Never show "loading" spinner on the insights page — use skeleton rows
- All three sections always visible — never hide sections that have no data, show empty state instead
- Computed_at timestamps shown as relative time ("3 days ago") not absolute
- Sample size always shown alongside metric — a 78% rate from 12 signals means nothing

---

## Outcome Tags

`OutcomeTag` appears on signal cards in the History page and in expanded analysis panels.

- Never shown on the live Dashboard — outcomes are not yet known for recent signals
- Always rendered to the right of the gap percentage on historical signal rows
- Four states: closed (green), narrowed (light green), persisted (amber), widened (red)
- null state: render nothing — never show a placeholder
- Tooltip on hover: show the actual gap_at_1h / gap_at_4h / gap_at_24h values as `font-mono text-xs`

---

## Do Nots (additions)

- Never show OutcomeTag on the live Dashboard signal feed — only in History
- Never color cause badges semantically — cause is neutral information, not a judgment
- Never show calibration chart with fewer than 5 data points — show empty state instead
- Never hide any Insights section because it has no data — always show empty state
