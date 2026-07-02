# UI Tokens

Design tokens for Arbitex. All colors, typography, spacing, and component values used throughout the dashboard. Use these exact values — never hardcode colors or use raw Tailwind color classes in components.

---

## Stack

- **React + Vite + TypeScript**
- **Tailwind CSS v3** with a custom config
- **shadcn/ui** for base primitives
- **Recharts** for all charts

---

## How to Use

All tokens defined in `tailwind.config.ts` under `theme.extend`. Reference them via Tailwind utility classes. Never hardcode hex values in components.

```tsx
// Correct
className="bg-surface-card text-text-primary border-border"

// Never — hardcoded hex
className="bg-[#1a1a2e] text-[#e2e8f0]"

// Never — raw Tailwind color scale
className="bg-gray-900 text-slate-200"
```

---

## Color Palette

### Background

| Token              | Hex (dark)  | Usage                            |
| ------------------ | ----------- | -------------------------------- |
| `bg-page`          | `#0f1117`   | Page background                  |
| `bg-surface`       | `#161b27`   | Primary card surface             |
| `bg-surface-raised`| `#1d2333`   | Elevated card, navbar            |
| `bg-surface-hover` | `#222840`   | Row hover state                  |
| `bg-input`         | `#1a2035`   | Input field background           |

### Text

| Token                | Hex         | Usage                                |
| -------------------- | ----------- | ------------------------------------ |
| `text-primary`       | `#e8eaf0`   | Headings, primary content            |
| `text-secondary`     | `#8892a4`   | Labels, subtitles, column headers    |
| `text-muted`         | `#535c6e`   | Timestamps, helper text              |

### Semantic

| Token                | Hex         | Usage                                        |
| -------------------- | ----------- | -------------------------------------------- |
| `text-arb`           | `#34d399`   | ARB signal text and gap percentage           |
| `bg-arb`             | `#064e3b`   | ARB badge background                         |
| `text-over`          | `#fbbf24`   | OVERROUND signal text                        |
| `bg-over`            | `#78350f`   | OVERROUND badge background                   |
| `text-danger`        | `#f87171`   | Failed run status, error states              |
| `bg-danger`          | `#450a0a`   | Danger badge background                      |
| `text-success`       | `#34d399`   | Completed run dot, positive values           |
| `text-accent`        | `#818cf8`   | Active nav item, links                       |
| `border-default`     | `#252d3d`   | All card and row borders                     |
| `border-strong`      | `#303a50`   | Emphasized borders, input focus              |

### Exchange Badges

| Exchange    | Background  | Text        |
| ----------- | ----------- | ----------- |
| Polymarket  | `#1e2d4a`   | `#60a5fa`   |
| Kalshi      | `#2a1f4a`   | `#a78bfa`   |

---

## tailwind.config.ts

```typescript
import type { Config } from "tailwindcss";

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        page: "#0f1117",
        surface: {
          DEFAULT: "#161b27",
          raised: "#1d2333",
          hover: "#222840",
          input: "#1a2035",
        },
        text: {
          primary: "#e8eaf0",
          secondary: "#8892a4",
          muted: "#535c6e",
          arb: "#34d399",
          over: "#fbbf24",
          danger: "#f87171",
          success: "#34d399",
          accent: "#818cf8",
        },
        border: {
          DEFAULT: "#252d3d",
          strong: "#303a50",
        },
        arb: {
          DEFAULT: "#34d399",
          bg: "#064e3b",
        },
        over: {
          DEFAULT: "#fbbf24",
          bg: "#78350f",
        },
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "Fira Code", "monospace"],
      },
      fontSize: {
        "2xs": ["10px", { lineHeight: "14px" }],
        xs: ["11px", { lineHeight: "16px" }],
        sm: ["12px", { lineHeight: "18px" }],
        base: ["13px", { lineHeight: "20px" }],
        md: ["14px", { lineHeight: "20px" }],
        lg: ["16px", { lineHeight: "24px" }],
        xl: ["20px", { lineHeight: "28px" }],
        "2xl": ["24px", { lineHeight: "32px" }],
        "stat": ["28px", { lineHeight: "36px" }],
      },
      borderRadius: {
        sm: "4px",
        DEFAULT: "6px",
        md: "8px",
        lg: "12px",
        pill: "9999px",
      },
    },
  },
  plugins: [],
} satisfies Config;
```

---

## Typography

| Element                   | Class                                              |
| ------------------------- | -------------------------------------------------- |
| Page section heading      | `text-lg font-medium text-text-primary`            |
| Card title                | `text-base font-medium text-text-primary`          |
| Column header             | `text-2xs font-medium uppercase tracking-widest text-text-secondary` |
| Body / row text           | `text-sm text-text-primary`                        |
| Secondary / label text    | `text-sm text-text-secondary`                      |
| Timestamp / muted text    | `text-xs text-text-muted`                          |
| Stat number               | `text-stat font-medium text-text-primary`          |
| Stat label                | `text-xs uppercase tracking-wider text-text-muted` |
| Gap percentage (arb)      | `text-base font-medium text-text-arb`              |
| Gap percentage (overround)| `text-base font-medium text-text-over`             |
| Price value               | `text-sm font-medium text-text-primary font-mono`  |

---

## Component Tokens

### Cards

```
background: bg-surface
border: 1px solid border-default
border-radius: rounded-lg (12px)
padding: p-4 (16px) or p-5 (20px)
```

No box shadows. Depth is created through color alone on a dark background.

### Stat Cards

```
background: bg-surface
border: none
border-radius: rounded-md (8px)
padding: p-3 (12px) p-4 (16px)
number: text-stat font-medium text-text-primary
label: text-xs uppercase tracking-wider text-text-muted
```

### Navbar

```
background: bg-surface-raised
border-bottom: 1px solid border-default
height: h-12 (48px)
padding: px-5
```

### Signal Cards

```
background: transparent
border: 1px solid border-default
border-radius: rounded-md (8px)
padding: p-3 (12px)
hover: bg-surface-hover
```

### Table Rows

```
border-bottom: 1px solid border-default
padding: py-2 px-0
hover: bg-surface-hover
no alternating row colors
```

### Signal Type Badges

```
border-radius: rounded-pill
padding: px-2 py-0.5
font-size: text-2xs
font-weight: font-medium
```

ARB badge: `bg-arb-bg text-text-arb`
OVERROUND badge: `bg-over-bg text-text-over`

### Exchange Badges

```
border-radius: rounded-sm (4px)
padding: px-1.5 py-0.5
font-size: text-2xs
```

Polymarket: `bg-[#1e2d4a] text-[#60a5fa]`
Kalshi: `bg-[#2a1f4a] text-[#a78bfa]`

### Run Status Dots

```
width: 6px
height: 6px
border-radius: rounded-full
```

Success: `bg-text-success`
Failed: `bg-text-danger`

### Buttons

**Primary:**
```
background: bg-text-accent / 10%
border: 1px solid text-accent / 30%
text: text-text-accent
border-radius: rounded-md
padding: px-3 py-1.5
font-size: text-sm
```

**Ghost:**
```
background: transparent
border: 1px solid border-default
text: text-text-secondary
hover: bg-surface-hover text-text-primary
border-radius: rounded-md
padding: px-3 py-1.5
```

### Form Inputs

```
background: bg-surface-input
border: 1px solid border-default
border-radius: rounded-md
padding: px-3 py-1.5
font-size: text-sm
text: text-text-primary
placeholder: text-text-muted
focus: border-border-strong ring-0
```

---

## Chart Colors

| Chart                       | Color                |
| --------------------------- | -------------------- |
| Price history line          | `#818cf8` (accent)   |
| Arb gap line                | `#34d399` (arb)      |
| Overround bars              | `#fbbf24` (over)     |
| Signal volume bars          | `#818cf8`            |
| Chart grid lines            | `#252d3d` (border)   |
| Chart axis labels           | `#535c6e` (muted)    |
| Chart tooltip bg            | `#1d2333` (raised)   |
| Chart tooltip border        | `#303a50`            |

---

## Spacing

| Token   | Value | Usage                          |
| ------- | ----- | ------------------------------ |
| `gap-2` | 8px   | Badge and tag gaps             |
| `gap-3` | 12px  | Within signal cards            |
| `gap-4` | 16px  | Between cards in a section     |
| `gap-5` | 20px  | Between page sections          |
| `p-3`   | 12px  | Compact card padding           |
| `p-4`   | 16px  | Standard card padding          |
| `p-5`   | 20px  | Large card padding             |

---

## Invariants

- Never use hex values directly in components — always use Tailwind token classes
- Never use Tailwind's built-in color scale (`bg-gray-900`, `text-green-400`) — use project tokens
- The dark background palette is fixed — never add light mode styles
- ARB signals always use green (`text-arb`, `bg-arb-bg`) — never any other color
- OVERROUND signals always use amber (`text-over`, `bg-over-bg`) — never any other color
- Exchange badges always use their designated colors — never generic gray
- All price values rendered in `font-mono` — never in the default sans font
- Chart Y axis for prices always has domain `[0, 1]` and formats as percentage
- No box shadows — depth through color only

---

## RAG Analysis UI Tokens

### Durability Badge Colors

| Value       | Background token | Text token           |
| ----------- | ---------------- | -------------------- |
| `durable`   | `bg-arb-bg`      | `text-text-arb`      |
| `noise`     | `bg-over-bg`     | `text-text-over`     |
| `uncertain` | `bg-surface-raised` | `text-text-secondary` |

### Analysis Panel

| Element                  | Token / Class                                      |
| ------------------------ | -------------------------------------------------- |
| Panel border top         | `border-t border-default`                          |
| Section label            | `text-xs uppercase tracking-wider text-text-muted` |
| Summary text             | `text-sm text-text-primary leading-relaxed`        |
| News headline            | `text-xs font-medium text-text-primary`            |
| News source + time       | `text-xs text-text-muted`                          |
| News relevance blurb     | `text-xs text-text-secondary leading-snug`         |
| Historical precedent     | `text-xs text-text-secondary leading-snug`         |
| Confidence score         | `text-xs font-mono text-text-muted`                |
| Skeleton loader bg       | `bg-surface-raised`                                |
| Failed state text        | `text-xs text-text-muted`                          |

### Confidence Score

Rendered as `Confidence: N/10` always in `font-mono`. No color coding — neutral `text-text-muted`. Never render as a progress bar or visual indicator.

### Analysis Status Colors

| Status      | Meaning                          | Display treatment                     |
| ----------- | -------------------------------- | ------------------------------------- |
| `pending`   | LLM not yet called               | Skeleton loader — 3 animated lines    |
| `complete`  | Analysis ready                   | Full analysis panel                   |
| `failed`    | LLM or parse error               | "Analysis unavailable" in muted text  |

---

## Updated tailwind.config.ts additions

Add these to the existing config under `theme.extend.colors`:

```typescript
// No new color tokens needed — analysis UI reuses existing semantic tokens:
// arb / over / surface-raised / text-primary / text-secondary / text-muted
// The durability badge reuses signal type badge colors intentionally —
// durable = arb green, noise = overround amber, uncertain = neutral
```

No new tokens required. The analysis UI is built entirely from existing tokens.

---

## Outcome Tag Tokens

| Outcome     | Background      | Text                |
| ----------- | --------------- | ------------------- |
| `closed`    | `bg-arb-bg`     | `text-text-arb`     |
| `narrowed`  | `bg-[#1a3a2a]`  | `text-[#6ee7b7]`    |
| `persisted` | `bg-over-bg`    | `text-text-over`    |
| `widened`   | `bg-[#450a0a]`  | `text-text-danger`  |

## Calibration Chart Tokens

| Accuracy Range | Bar Color   | Meaning            |
| -------------- | ----------- | ------------------ |
| > 70%          | `#34d399`   | Reliable classifier|
| 50–70%         | `#fbbf24`   | Uncertain          |
| < 50%          | `#f87171`   | Worse than random  |

## Cause Badge Tokens

Used inside `SignalAnalysis` to show the classified cause.

```
background: bg-surface-raised
border: 1px solid border-strong
text: text-text-secondary
border-radius: rounded-pill
padding: px-2 py-0.5
font-size: text-2xs
```

Cause badge is always neutral — never semantic color. The cause is a classification, not a judgment.
