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
        stat: ["28px", { lineHeight: "36px" }],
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
