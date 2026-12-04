/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        // Design plan: physical materials of a Ugandan school office —
        // chalkboard, manila folder, exercise-book cover, ink, stamp.
        chalkboard: {
          DEFAULT: "#1F3B2E",
          light: "#2C5241",
          dark: "#15291F",
        },
        manila: {
          DEFAULT: "#F2E9D3",
          dark: "#E8DBBC",
        },
        marigold: {
          DEFAULT: "#C68A2E",
          light: "#DDA84F",
          dark: "#8A5C16",
        },
        ink: "#1B2A4A",
        stamp: "#A8452F",
      },
      fontFamily: {
        display: ["'Fraunces'", "serif"],
        body: ["'Public Sans'", "sans-serif"],
        data: ["'IBM Plex Mono'", "monospace"],
      },
      backgroundImage: {
        "ruled-lines":
          "repeating-linear-gradient(to bottom, transparent, transparent 34px, rgba(27,42,74,0.06) 35px)",
      },
    },
  },
  plugins: [],
};
