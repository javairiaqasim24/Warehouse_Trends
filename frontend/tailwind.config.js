/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {
      fontFamily: { sans: ['"Plus Jakarta Sans"', 'ui-sans-serif', 'system-ui', 'sans-serif'] },
      colors: {
        cream: { 50: '#fffdf9', 100: '#fff8ef', 200: '#fbefdf' },
        lavender: { 50: '#f6f3ff', 100: '#ede8ff', 200: '#ddd3ff', 300: '#c4b5fd', 400: '#a58cf2', 500: '#7c5cd6', 600: '#6646c2', 700: '#52369e' },
        blush: { 50: '#fff4f8', 100: '#ffe4ef', 200: '#ffc9de', 300: '#f9a3c5', 500: '#e8669e', 600: '#c9447f' },
        mint: { 50: '#effdf8', 100: '#d5f8ec', 200: '#aef0d9', 500: '#0fa587', 600: '#0b8a71' },
        peach: { 50: '#fff7ed', 100: '#ffedd5', 500: '#e49b12' },
        plum: { 950: '#141120', 900: '#1a1628', 850: '#211d31', 800: '#2a253d', 700: '#3a3452', 400: '#9a93b8', 300: '#c3bddb' },
        ink: { 900: '#2b2540', 700: '#4d4566', 500: '#776f8f', 400: '#9a93ad' },
      },
      boxShadow: {
        soft: '0 1px 2px rgba(80, 60, 140, 0.04), 0 8px 24px -8px rgba(80, 60, 140, 0.12)',
        lift: '0 2px 4px rgba(80, 60, 140, 0.06), 0 16px 40px -12px rgba(80, 60, 140, 0.22)',
      },
      borderRadius: { '4xl': '2rem' },
      keyframes: {
        rise: { '0%': { opacity: 0, transform: 'translateY(8px)' }, '100%': { opacity: 1, transform: 'none' } },
        shimmer: { '0%': { backgroundPosition: '-400px 0' }, '100%': { backgroundPosition: '400px 0' } },
        float: { '0%,100%': { transform: 'translateY(0)' }, '50%': { transform: 'translateY(-4px)' } },
      },
      animation: {
        rise: 'rise .45s cubic-bezier(.2,.8,.2,1) both',
        shimmer: 'shimmer 1.4s linear infinite',
        float: 'float 3s ease-in-out infinite',
      },
    },
  },
  plugins: [],
}
