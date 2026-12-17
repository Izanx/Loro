// Configuración de Tailwind del CSS estático de la web (ver scripts/build_tailwind.sh).
// Es la misma que tenía chat.html en línea. setup.html y welcome.html usaban una versión
// sin «xs», «sm» ni «scrim»; ninguna de sus clases usa esos nombres, así que el CSS sirve a las tres.
const path = require('node:path');

const WEB = path.resolve(__dirname, '../../server/loro_api/web');

module.exports = {
  content: [
    path.join(WEB, '*.html'),
    path.join(WEB, 'static', '**', '*.js'),
    // Las bibliotecas de terceros no usan clases de Tailwind.
    '!' + path.join(WEB, 'static', 'vendor', '**'),
  ],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        'primary': 'rgb(var(--lo-primary) / <alpha-value>)',
        'on-primary': 'rgb(var(--lo-on-primary) / <alpha-value>)',
        'primary-container': 'rgb(var(--lo-primary-container) / <alpha-value>)',
        'on-primary-container': 'rgb(var(--lo-on-primary-container) / <alpha-value>)',
        'secondary': 'rgb(var(--lo-secondary) / <alpha-value>)',
        'on-secondary': 'rgb(var(--lo-on-secondary) / <alpha-value>)',
        'secondary-container': 'rgb(var(--lo-secondary-container) / <alpha-value>)',
        'on-secondary-container': 'rgb(var(--lo-on-secondary-container) / <alpha-value>)',
        'tertiary': 'rgb(var(--lo-tertiary) / <alpha-value>)',
        'on-tertiary': 'rgb(var(--lo-on-tertiary) / <alpha-value>)',
        'tertiary-container': 'rgb(var(--lo-tertiary-container) / <alpha-value>)',
        'on-tertiary-container': 'rgb(var(--lo-on-tertiary-container) / <alpha-value>)',
        'background': 'rgb(var(--lo-background) / <alpha-value>)',
        'on-background': 'rgb(var(--lo-on-background) / <alpha-value>)',
        'surface': 'rgb(var(--lo-surface) / <alpha-value>)',
        'surface-container-low': 'rgb(var(--lo-surface-low) / <alpha-value>)',
        'surface-container': 'rgb(var(--lo-surface-container) / <alpha-value>)',
        'surface-container-high': 'rgb(var(--lo-surface-high) / <alpha-value>)',
        'surface-container-highest': 'rgb(var(--lo-surface-highest) / <alpha-value>)',
        'on-surface': 'rgb(var(--lo-on-surface) / <alpha-value>)',
        'on-surface-variant': 'rgb(var(--lo-on-surface-variant) / <alpha-value>)',
        'outline': 'rgb(var(--lo-outline) / <alpha-value>)',
        'outline-variant': 'rgb(var(--lo-outline-variant) / <alpha-value>)',
        'success': 'rgb(var(--lo-success) / <alpha-value>)',
        'on-success': 'rgb(var(--lo-on-success) / <alpha-value>)',
        'success-container': 'rgb(var(--lo-success-container) / <alpha-value>)',
        'on-success-container': 'rgb(var(--lo-on-success-container) / <alpha-value>)',
        'warning': 'rgb(var(--lo-warning) / <alpha-value>)',
        'on-warning': 'rgb(var(--lo-on-warning) / <alpha-value>)',
        'warning-container': 'rgb(var(--lo-warning-container) / <alpha-value>)',
        'on-warning-container': 'rgb(var(--lo-on-warning-container) / <alpha-value>)',
        'error': 'rgb(var(--lo-error) / <alpha-value>)',
        'on-error': 'rgb(var(--lo-on-error) / <alpha-value>)',
        'error-container': 'rgb(var(--lo-error-container) / <alpha-value>)',
        'on-error-container': 'rgb(var(--lo-on-error-container) / <alpha-value>)',
        'scrim': 'rgb(var(--lo-scrim) / <alpha-value>)',
      },
      // Los radios de los contenedores son los de daisyUI (--rounded-btn .5rem, --rounded-box 1rem): lo que aún use
      // rounded-* (tarjetas, avisos, miniaturas) queda con la misma forma que los componentes. «full» es para círculos.
      borderRadius: {
        'xs': '.25rem',
        'sm': '.25rem',
        'DEFAULT': '.5rem',
        'md': '.5rem',
        'lg': '.5rem',
        'xl': '1rem',
        '2xl': '1rem',
        '3xl': '1rem',
        'full': '9999px',
      },
      fontFamily: {
        'display': ['"Alata"', 'sans-serif'],
        'headline': ['"Alata"', 'sans-serif'],
        'title': ['"Instrument Sans"', 'sans-serif'],
        'body': ['"Instrument Sans"', 'sans-serif'],
        'label': ['"Instrument Sans"', 'sans-serif'],
        'code': ['"Source Code Pro"', 'monospace'],
      },
    },
  },
  plugins: [
    require('@tailwindcss/forms'),
    require('@tailwindcss/container-queries'),
    require('daisyui'),
  ],
  daisyui: {
    themes: false,
    darkTheme: false,
    base: false,
    styled: true,
    utils: true,
    logs: false,
  },
};
