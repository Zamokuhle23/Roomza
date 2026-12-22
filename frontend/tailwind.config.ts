import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        navy: {
          950: "#050A14",
          900: "#070D19",
          800: "#0B1528",
          700: "#11203B",
          600: "#1B3159",
        },
        gold: {
          200: "#F4E4B0",
          300: "#E8CE7A",
          400: "#D4AF37",
          500: "#B89122",
          600: "#917014",
        },
        alabaster: {
          50: "#FAF9F6",
          100: "#F4F1EA",
          200: "#EAE4D7",
        },
      },
      fontFamily: {
        serif: ["var(--font-cormorant)", "Georgia", "serif"],
        sans: ["var(--font-jakarta)", "system-ui", "sans-serif"],
        mono: ["var(--font-mono)", "monospace"],
      },
      boxShadow: {
        luxury: "0 25px 60px -15px rgba(7, 13, 25, 0.25)",
        goldGlow: "0 0 40px -10px rgba(212, 175, 55, 0.35)",
      },
    },
  },
  plugins: [],
};

export default config;
