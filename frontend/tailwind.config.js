/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#1F2A4D",
        marigold: "#F2A43A",
        cream: "#FAF6EE",
        "ink-soft": "#5C6788",
      },
      fontFamily: {
        sans: ["Jost", "Noto Sans Devanagari", "sans-serif"],
      },
      boxShadow: {
        paper: "0 12px 40px rgba(31, 42, 77, 0.07)",
        mic: "0 10px 24px rgba(242, 164, 58, 0.38)",
      },
    },
  },
  plugins: [],
};
