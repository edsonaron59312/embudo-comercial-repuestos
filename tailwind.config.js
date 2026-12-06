/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    "./app_embudo/templates/**/*.html",
    "./app_embudo/static/js/**/*.js",
  ],
  safelist: [
    "hidden",
    "block",
    "flex",
    "inline-flex",
    "grid",
    "rotate-180",
    "-translate-x-full",
    "translate-x-0",
    "w-60",
    "w-16",
    "opacity-0",
    "opacity-100",
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "BlinkMacSystemFont", "Segoe UI", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "Menlo", "Monaco", "Consolas", "monospace"],
      },
    },
  },
  plugins: [],
};
