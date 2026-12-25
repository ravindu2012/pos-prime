import preset from 'frappe-ui/tailwind'

const gray = Object.fromEntries(
  [50, 100, 200, 300, 400, 500, 600, 700, 800, 900, 950].map((shade) => [
    shade,
    `rgb(var(--pos-gray-${shade}) / <alpha-value>)`,
  ])
)

/** @type {import('tailwindcss').Config} */
export default {
  presets: [preset],
  important: true,
  corePlugins: {
    preflight: false,
  },
  content: [
    './index.html',
    './src/**/*.{vue,js,ts,jsx,tsx}',
    './node_modules/frappe-ui/src/components/**/*.{vue,js,ts}',
  ],
  theme: {
    extend: {
      colors: { gray },
    },
  },
  plugins: [],
}
