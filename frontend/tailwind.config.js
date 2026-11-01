/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#1b2422",
        canvas: "#f3f0ea",
        card: "#fffcf8",
        line: "#e3dcd2",
        teal: "#0f6e68",
        moss: "#1f6b45",
        clay: "#9f2d2d",
        amber: "#8a5a12",
      },
      fontFamily: {
        sans: ["IBM Plex Sans", "Segoe UI", "sans-serif"],
        mono: ["IBM Plex Mono", "ui-monospace", "monospace"],
      },
    },
  },
  plugins: [],
};
