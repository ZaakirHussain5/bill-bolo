/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#1F2A5C",
        marigold: "#F2A23A",
        cream: "#FAF6EE",
        "ink-soft": "#5C6788",
      },
      fontFamily: {
        sans: ["Jost", "Noto Sans Devanagari", "sans-serif"],
      },
      boxShadow: {
        paper: "0 12px 40px rgba(31, 42, 92, 0.06)",
        mic: "0 14px 30px rgba(242, 162, 58, 0.45)",
      },
    },
  },
  plugins: [],
};
