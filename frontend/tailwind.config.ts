import type { Config } from "tailwindcss";

/**
 * One accent ramp, one elevation ramp, semantic status colours.
 *
 * The elevation scale is deliberately shallow: two layered shadows at low
 * opacity read as "lifted paper" rather than the drop-shadow look that makes an
 * interface feel busy. Anything heavier than `e3` is a modal.
 */
const config: Config = {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        brand: {
          50: "#eef6ff", 100: "#d9ecff", 200: "#bcdcff", 300: "#8ec5ff",
          400: "#59a3ff", 500: "#317dff", 600: "#1a5eeb", 700: "#1749c4",
          800: "#193f9f", 900: "#1a397e",
        },
        // Semantic aliases so status meaning survives a palette change.
        success: {
          50: "#ecfdf5", 200: "#a7f3d0", 400: "#34d399", 500: "#10b981",
          600: "#059669", 700: "#047857",
        },
        danger: {
          50: "#fff1f2", 200: "#fecdd3", 400: "#fb7185", 500: "#f43f5e",
          600: "#e11d48", 700: "#be123c",
        },
        warning: {
          50: "#fffbeb", 200: "#fde68a", 400: "#fbbf24", 500: "#f59e0b",
          600: "#d97706", 700: "#b45309",
        },
      },
      boxShadow: {
        e1: "0 1px 2px rgba(16,24,40,0.04), 0 1px 3px rgba(16,24,40,0.03)",
        e2: "0 2px 4px rgba(16,24,40,0.04), 0 8px 20px rgba(16,24,40,0.06)",
        e3: "0 8px 16px rgba(16,24,40,0.06), 0 20px 48px rgba(16,24,40,0.10)",
        // Pressed/selected inner state for palette buttons and toggles.
        inset: "inset 0 1px 2px rgba(16,24,40,0.06)",
      },
      borderRadius: {
        xl: "0.75rem",    // controls
        "2xl": "1rem",    // cards
        "3xl": "1.25rem", // hero / modal
      },
      transitionTimingFunction: {
        out: "cubic-bezier(0.22, 1, 0.36, 1)",
      },
    },
  },
  plugins: [],
};
export default config;
