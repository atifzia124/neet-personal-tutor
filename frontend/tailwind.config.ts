import type { Config } from "tailwindcss";

/**
 * Tailwind's own palette, verbatim — which is the closest thing the industry has
 * to a standard, and what most people already read as "looks right".
 *
 * **Slate** for every surface, border and text level. **Indigo** as the one
 * accent. **Emerald / amber / rose** reserved strictly for state and never for
 * decoration: if something is amber it needs attention, if it is rose it is
 * costing marks. Nothing is coloured to look nice.
 *
 * The elevation scale is deliberately shallow. Two layered shadows at low
 * opacity read as "lifted paper"; anything heavier reads as a modal, and an
 * interface where every card floats reads as busy.
 */
const config: Config = {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: [
          "Inter",
          "ui-sans-serif",
          "system-ui",
          "-apple-system",
          "Segoe UI",
          "sans-serif",
        ],
      },
      colors: {
        // Indigo 500/600/700 with the tints the UI actually uses.
        brand: {
          50: "#eef2ff", 100: "#e0e7ff", 200: "#c7d2fe", 300: "#a5b4fc",
          400: "#818cf8", 500: "#6366f1", 600: "#4f46e5", 700: "#4338ca",
          800: "#3730a3", 900: "#312e81",
        },
        // Semantic aliases so status meaning survives a palette change.
        success: {
          50: "#ecfdf5", 100: "#d1fae5", 200: "#a7f3d0", 400: "#34d399",
          500: "#10b981", 600: "#059669", 700: "#047857",
        },
        danger: {
          50: "#fff1f2", 100: "#ffe4e6", 200: "#fecdd3", 400: "#fb7185",
          500: "#f43f5e", 600: "#e11d48", 700: "#be123c",
        },
        warning: {
          50: "#fffbeb", 100: "#fef3c7", 200: "#fde68a", 400: "#fbbf24",
          500: "#f59e0b", 600: "#d97706", 700: "#b45309",
        },
      },
      boxShadow: {
        e1: "0 1px 2px 0 rgb(0 0 0 / 0.05)",
        e2: "0 1px 3px 0 rgb(0 0 0 / 0.07), 0 1px 2px -1px rgb(0 0 0 / 0.06)",
        e3: "0 4px 6px -1px rgb(0 0 0 / 0.07), 0 2px 4px -2px rgb(0 0 0 / 0.05)",
        e4: "0 10px 15px -3px rgb(0 0 0 / 0.08), 0 4px 6px -4px rgb(0 0 0 / 0.05)",
        pop: "0 24px 48px -12px rgb(15 23 42 / 0.28)",
      },
      borderRadius: {
        // 8 / 10 / 14 / 18, the four steps the whole interface uses.
        lg: "0.5rem",
        xl: "0.625rem",
        "2xl": "0.875rem",
        "3xl": "1.125rem",
      },
      transitionTimingFunction: {
        out: "cubic-bezier(0.22, 1, 0.36, 1)",
      },
    },
  },
  plugins: [],
};
export default config;
