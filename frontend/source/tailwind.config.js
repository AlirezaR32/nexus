/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: {
          950: "#07080b",
          900: "#0a0c11",
          850: "#0d1016",
          800: "#11141b",
          750: "#151922",
          700: "#1b2029",
          600: "#252b36",
          500: "#333a47",
        },
        accent: {
          DEFAULT: "#3ddbd9",
          soft: "#2ba8a6",
          dim: "#164e4d",
        },
        danger: "#ff5d5d",
        warn: "#f5b544",
        good: "#4ade80",
      },
      fontFamily: {
        sans: ["Inter", "ui-sans-serif", "system-ui", "-apple-system", "Segoe UI", "Roboto", "sans-serif"],
        mono: ["ui-monospace", "SFMono-Regular", "JetBrains Mono", "Menlo", "Consolas", "monospace"],
      },
      fontSize: {
        "2xs": ["0.6875rem", { lineHeight: "1rem" }],
      },
      boxShadow: {
        panel: "0 1px 0 0 rgba(255,255,255,0.04) inset, 0 12px 32px -16px rgba(0,0,0,0.8)",
      },
      keyframes: {
        pulseDot: {
          "0%,100%": { opacity: "1", transform: "scale(1)" },
          "50%": { opacity: "0.35", transform: "scale(0.85)" },
        },
        slideUp: {
          from: { opacity: "0", transform: "translateY(6px)" },
          to: { opacity: "1", transform: "translateY(0)" },
        },
        fadeIn: { from: { opacity: "0" }, to: { opacity: "1" } },
      },
      animation: {
        pulseDot: "pulseDot 2s ease-in-out infinite",
        slideUp: "slideUp 180ms ease-out",
        fadeIn: "fadeIn 140ms ease-out",
      },
    },
  },
  plugins: [],
};
