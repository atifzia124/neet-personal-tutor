import type { Config } from "tailwindcss";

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
      },
    },
  },
  plugins: [],
};
export default config;
