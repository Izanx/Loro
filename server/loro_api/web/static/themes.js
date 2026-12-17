/* IDE color palettes shared between chat.html and setup.html.
   Each theme defines contrast-verified Dark and Light CSS variable sets (--lo-*). */
window.LoroThemes = (() => {
  const hexToRgb = (hex) => {
    const h = hex.replace('#', '');
    return `${parseInt(h.slice(0, 2), 16)} ${parseInt(h.slice(2, 4), 16)} ${parseInt(h.slice(4, 6), 16)}`;
  };

  // daisyUI v4 reads its colours as "L% C H" (OKLCH) triplets in --p, --b1, --bc… The palette is in hex,
  // so it is converted here once per palette: every daisyUI component then wears Loro's colours.
  const hexToOklch = (hex) => {
    const h = hex.replace('#', '');
    const lin = [0, 2, 4].map((i) => {
      const c = parseInt(h.slice(i, i + 2), 16) / 255;
      return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    });
    const [r, g, b] = lin;
    const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
    const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
    const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
    const L = 0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s;
    const A = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s;
    const B = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s;
    const C = Math.hypot(A, B);
    const H = C < 0.0001 ? 0 : ((Math.atan2(B, A) * 180) / Math.PI + 360) % 360;
    return `${(L * 100).toFixed(2)}% ${C.toFixed(4)} ${H.toFixed(2)}`;
  };

  const daisyVars = (p, light) => ({
    '--b1': hexToOklch(p.surfaceLow),
    '--b2': hexToOklch(p.surfaceContainer),
    '--b3': hexToOklch(p.surfaceHigh),
    '--bc': hexToOklch(p.text),
    '--p': hexToOklch(p.primary),
    '--pc': hexToOklch(p.onPrimary),
    '--s': hexToOklch(p.primaryContainer),
    '--sc': hexToOklch(p.onPrimaryContainer),
    '--a': hexToOklch(p.tertiary),
    '--ac': hexToOklch(p.onTertiary),
    '--n': hexToOklch(p.surfaceHighest),
    '--nc': hexToOklch(p.text),
    '--in': hexToOklch(p.secondaryContainer),
    '--inc': hexToOklch(p.onSecondaryContainer),
    '--su': hexToOklch(p.successContainer),
    '--suc': hexToOklch(p.onSuccessContainer),
    '--wa': hexToOklch(light ? '#FFDEAD' : '#3B2B12'),
    '--wac': hexToOklch(light ? '#2C1600' : '#FDE68A'),
    '--er': hexToOklch(p.errorContainer),
    '--erc': hexToOklch(p.onErrorContainer),
  });

  const makeVars = (p, light) => ({
    ...daisyVars(p, light),
    '--lo-primary': hexToRgb(p.primary),
    '--lo-on-primary': hexToRgb(p.onPrimary),
    '--lo-primary-container': hexToRgb(p.primaryContainer),
    '--lo-on-primary-container': hexToRgb(p.onPrimaryContainer),
    '--lo-secondary': hexToRgb(p.secondary),
    '--lo-on-secondary': hexToRgb(p.onSecondary),
    '--lo-secondary-container': hexToRgb(p.secondaryContainer),
    '--lo-on-secondary-container': hexToRgb(p.onSecondaryContainer),
    '--lo-tertiary': hexToRgb(p.tertiary),
    '--lo-on-tertiary': hexToRgb(p.onTertiary),
    '--lo-tertiary-container': hexToRgb(p.tertiaryContainer),
    '--lo-on-tertiary-container': hexToRgb(p.onTertiaryContainer),
    '--lo-background': hexToRgb(p.bg),
    '--lo-on-background': hexToRgb(p.text),
    '--lo-surface': hexToRgb(p.bg),
    '--lo-surface-low': hexToRgb(p.surfaceLow),
    '--lo-surface-container': hexToRgb(p.surfaceContainer),
    '--lo-surface-high': hexToRgb(p.surfaceHigh),
    '--lo-surface-highest': hexToRgb(p.surfaceHighest),
    '--lo-on-surface': hexToRgb(p.text),
    '--lo-on-surface-variant': hexToRgb(p.textMuted),
    '--lo-outline': hexToRgb(p.outline),
    '--lo-outline-variant': hexToRgb(p.outlineVariant),
    '--lo-success': hexToRgb(p.success),
    '--lo-on-success': hexToRgb(light ? '#FFFFFF' : '#052E16'),
    '--lo-success-container': hexToRgb(p.successContainer),
    '--lo-on-success-container': hexToRgb(p.onSuccessContainer),
    '--lo-warning': hexToRgb(p.warning),
    '--lo-on-warning': hexToRgb(light ? '#FFFFFF' : '#2C1600'),
    '--lo-warning-container': hexToRgb(light ? '#FFDEAD' : '#3B2B12'),
    '--lo-on-warning-container': hexToRgb(light ? '#2C1600' : '#FDE68A'),
    '--lo-error': hexToRgb(p.error),
    '--lo-on-error': hexToRgb(light ? '#FFFFFF' : '#690005'),
    '--lo-error-container': hexToRgb(p.errorContainer),
    '--lo-on-error-container': hexToRgb(p.onErrorContainer),
    '--lo-scrim': '0 0 0',
    '--lo-scroll-track': p.surfaceLow,
    '--lo-scroll-thumb': p.outlineVariant,
    '--lo-scroll-thumb-hover': p.outline,
    '--lo-diff-add-bg': light ? 'rgba(20, 108, 46, 0.12)' : 'rgba(74, 222, 128, 0.14)',
    '--lo-diff-add-fg': p.success,
    '--lo-diff-del-bg': light ? 'rgba(179, 38, 30, 0.12)' : 'rgba(255, 180, 171, 0.14)',
    '--lo-diff-del-fg': p.error,
    '--lo-diff-hunk-bg': light ? 'rgba(0, 102, 134, 0.10)' : 'rgba(125, 211, 252, 0.12)',
    '--lo-diff-hunk-fg': p.tertiary,
  });

  const THEMES = [
    {
      id: 'loro',
      name: 'Loro',
      dark: {
        bg: '#0E0F14', surfaceLow: '#171923', surfaceContainer: '#1E2230', surfaceHigh: '#232734', surfaceHighest: '#2C3142',
        outline: '#5A5E68', outlineVariant: '#2C3142',
        primary: '#8AB4F8', onPrimary: '#003061', primaryContainer: '#1E3A5F', onPrimaryContainer: '#D5E3FF',
        secondary: '#C58AF9', onSecondary: '#2D004F', secondaryContainer: '#3D2459', onSecondaryContainer: '#F1DAFF',
        tertiary: '#7DD3FC', onTertiary: '#003547', tertiaryContainer: '#123B4F', onTertiaryContainer: '#C0E8FF',
        text: '#E8EAED', textMuted: '#A7ABB6',
        success: '#4ADE80', successContainer: '#133524', onSuccessContainer: '#86EFAC',
        warning: '#FBBF24', error: '#FFB4AB', errorContainer: '#5C1414', onErrorContainer: '#FFDAD6',
      },
      light: {
        bg: '#F8FAFD', surfaceLow: '#F0F4F9', surfaceContainer: '#E9EEF6', surfaceHigh: '#DDE3EA', surfaceHighest: '#D2D9E3',
        outline: '#747775', outlineVariant: '#C4C7C5',
        primary: '#1558B0', onPrimary: '#FFFFFF', primaryContainer: '#D3E3FD', onPrimaryContainer: '#041E49',
        secondary: '#7B43AD', onSecondary: '#FFFFFF', secondaryContainer: '#F1DAFF', onSecondaryContainer: '#2D004F',
        tertiary: '#006686', onTertiary: '#FFFFFF', tertiaryContainer: '#C2E7FF', onTertiaryContainer: '#001D35',
        text: '#1F1F1F', textMuted: '#444746',
        success: '#146C2E', successContainer: '#C4EED0', onSuccessContainer: '#072711',
        warning: '#8C5000', error: '#B3261E', errorContainer: '#F9DEDC', onErrorContainer: '#410E0B',
      },
    },
    {
      id: 'dracula',
      name: 'Dracula',
      dark: {
        bg: '#1E1F29', surfaceLow: '#242634', surfaceContainer: '#282A36', surfaceHigh: '#323546', surfaceHighest: '#3D4155',
        outline: '#6272A4', outlineVariant: '#3B3F54',
        primary: '#BD93F9', onPrimary: '#1A0F2E', primaryContainer: '#3D2E5E', onPrimaryContainer: '#EDE2FF',
        secondary: '#FF79C6', onSecondary: '#2F071E', secondaryContainer: '#4F2442', onSecondaryContainer: '#FFD8EE',
        tertiary: '#8BE9FD', onTertiary: '#00323B', tertiaryContainer: '#164652', onTertiaryContainer: '#C8F5FF',
        text: '#F8F8F2', textMuted: '#B6BEDB',
        success: '#50FA7B', successContainer: '#163D24', onSuccessContainer: '#B7FFD0',
        warning: '#F1FA8C', error: '#FF6E6E', errorContainer: '#5B1A1F', onErrorContainer: '#FFDAD8',
      },
      light: {
        bg: '#F8F7FC', surfaceLow: '#F1EFF8', surfaceContainer: '#E8E4F3', surfaceHigh: '#DED8EC', surfaceHighest: '#D1C9E3',
        outline: '#6E6A86', outlineVariant: '#CFC9DF',
        primary: '#6D28D9', onPrimary: '#FFFFFF', primaryContainer: '#E9DDFD', onPrimaryContainer: '#270C54',
        secondary: '#B82574', onSecondary: '#FFFFFF', secondaryContainer: '#FCE0EE', onSecondaryContainer: '#420826',
        tertiary: '#02778D', onTertiary: '#FFFFFF', tertiaryContainer: '#CBEFF7', onTertiaryContainer: '#002730',
        text: '#1E1D28', textMuted: '#4F4B66',
        success: '#146C2E', successContainer: '#C4EED0', onSuccessContainer: '#072711',
        warning: '#8C5000', error: '#B3261E', errorContainer: '#F9DEDC', onErrorContainer: '#410E0B',
      },
    },
    {
      id: 'one',
      name: 'One Dark',
      dark: {
        bg: '#1E222A', surfaceLow: '#232730', surfaceContainer: '#282C34', surfaceHigh: '#313640', surfaceHighest: '#3A404D',
        outline: '#5C6370', outlineVariant: '#373D49',
        primary: '#61AFEF', onPrimary: '#04253F', primaryContainer: '#1E3A52', onPrimaryContainer: '#D1EAFF',
        secondary: '#C678DD', onSecondary: '#2B0D36', secondaryContainer: '#3F234B', onSecondaryContainer: '#F3D9FC',
        tertiary: '#56B6C2', onTertiary: '#003238', tertiaryContainer: '#16454C', onTertiaryContainer: '#C5F2F7',
        text: '#E2E6EE', textMuted: '#9DA5B4',
        success: '#98C379', successContainer: '#213B1D', onSuccessContainer: '#C6EBAA',
        warning: '#E5C07B', error: '#E06C75', errorContainer: '#561E24', onErrorContainer: '#FFDAD9',
      },
      light: {
        bg: '#FAFAFA', surfaceLow: '#F2F3F5', surfaceContainer: '#EAECEF', surfaceHigh: '#DFE2E7', surfaceHighest: '#D4D8DF',
        outline: '#757982', outlineVariant: '#C8CDD6',
        primary: '#1F6FEB', onPrimary: '#FFFFFF', primaryContainer: '#D8E7FE', onPrimaryContainer: '#06214D',
        secondary: '#9B2CB8', onSecondary: '#FFFFFF', secondaryContainer: '#F3DCFA', onSecondaryContainer: '#360742',
        tertiary: '#017A8C', onTertiary: '#FFFFFF', tertiaryContainer: '#C7F0F6', onTertiaryContainer: '#00272E',
        text: '#23262E', textMuted: '#525763',
        success: '#1A7431', successContainer: '#C7EED1', onSuccessContainer: '#072910',
        warning: '#9A5700', error: '#C0262D', errorContainer: '#FADBD8', onErrorContainer: '#410E0B',
      },
    },
    {
      id: 'nord',
      name: 'Nord',
      dark: {
        bg: '#232831', surfaceLow: '#292F3B', surfaceContainer: '#2E3440', surfaceHigh: '#3B4252', surfaceHighest: '#434C5E',
        outline: '#616E88', outlineVariant: '#3E4759',
        primary: '#88C0D0', onPrimary: '#0B252D', primaryContainer: '#26434D', onPrimaryContainer: '#D6F3FA',
        secondary: '#B48EAD', onSecondary: '#291625', secondaryContainer: '#422F3F', onSecondaryContainer: '#F4E2F0',
        tertiary: '#81A1C1', onTertiary: '#0E2236', tertiaryContainer: '#25394D', onTertiaryContainer: '#D6E8FA',
        text: '#ECEFF4', textMuted: '#B4BECE',
        success: '#A3BE8C', successContainer: '#283B22', onSuccessContainer: '#D3EBC0',
        warning: '#EBCB8B', error: '#BF616A', errorContainer: '#522228', onErrorContainer: '#FADADF',
      },
      light: {
        bg: '#F6F8FB', surfaceLow: '#ECEFF4', surfaceContainer: '#E5E9F0', surfaceHigh: '#D8DEE9', surfaceHighest: '#CBD3E1',
        outline: '#687387', outlineVariant: '#C3CBD9',
        primary: '#2E6F88', onPrimary: '#FFFFFF', primaryContainer: '#D2EBF3', onPrimaryContainer: '#092632',
        secondary: '#7D4D74', onSecondary: '#FFFFFF', secondaryContainer: '#EFE0EC', onSecondaryContainer: '#2E1329',
        tertiary: '#3B628C', onTertiary: '#FFFFFF', tertiaryContainer: '#D4E4F5', onTertiaryContainer: '#0C2138',
        text: '#242933', textMuted: '#4C566A',
        success: '#346D3C', successContainer: '#CDEBD1', onSuccessContainer: '#0D2912',
        warning: '#8E5A00', error: '#B02A37', errorContainer: '#F8DADD', onErrorContainer: '#40090F',
      },
    },
    {
      id: 'tokyo',
      name: 'Tokyo Night',
      dark: {
        bg: '#16161E', surfaceLow: '#1A1B26', surfaceContainer: '#24283B', surfaceHigh: '#2B3047', surfaceHighest: '#343B58',
        outline: '#565F89', outlineVariant: '#323750',
        primary: '#7AA2F7', onPrimary: '#0A1D47', primaryContainer: '#223663', onPrimaryContainer: '#D5E2FF',
        secondary: '#BB9AF7', onSecondary: '#271347', secondaryContainer: '#3A2A5C', onSecondaryContainer: '#ECE0FF',
        tertiary: '#7DCFFF', onTertiary: '#002D42', tertiaryContainer: '#153F57', onTertiaryContainer: '#C9ECFF',
        text: '#D5DCF2', textMuted: '#9AA5CE',
        success: '#9ECE6A', successContainer: '#223B1A', onSuccessContainer: '#D1F2AE',
        warning: '#E0AF68', error: '#F7768E', errorContainer: '#5A1B29', onErrorContainer: '#FFD8E0',
      },
      light: {
        bg: '#F4F5F8', surfaceLow: '#E9EBF1', surfaceContainer: '#DFE2EC', surfaceHigh: '#D3D7E4', surfaceHighest: '#C6CCE0',
        outline: '#6C738B', outlineVariant: '#C2C7D6',
        primary: '#2959AA', onPrimary: '#FFFFFF', primaryContainer: '#D4E2FA', onPrimaryContainer: '#081F4A',
        secondary: '#7847BD', onSecondary: '#FFFFFF', secondaryContainer: '#EAE0FA', onSecondaryContainer: '#260E4A',
        tertiary: '#0F6E96', onTertiary: '#FFFFFF', tertiaryContainer: '#CBEBFA', onTertiaryContainer: '#042536',
        text: '#24283B', textMuted: '#4E5570',
        success: '#296E2B', successContainer: '#CBEAC9', onSuccessContainer: '#0A290B',
        warning: '#8F5300', error: '#B8253E', errorContainer: '#FADCE1', onErrorContainer: '#400611',
      },
    },
    {
      id: 'catppuccin',
      name: 'Catppuccin',
      dark: {
        bg: '#181825', surfaceLow: '#1E1E2E', surfaceContainer: '#262637', surfaceHigh: '#313244', surfaceHighest: '#3E4057',
        outline: '#6C7086', outlineVariant: '#3B3D52',
        primary: '#89B4FA', onPrimary: '#091E42', primaryContainer: '#23375E', onPrimaryContainer: '#D8E7FF',
        secondary: '#CBA6F7', onSecondary: '#291145', secondaryContainer: '#3E2B59', onSecondaryContainer: '#EFE0FF',
        tertiary: '#94E2D5', onTertiary: '#00302A', tertiaryContainer: '#134740', onTertiaryContainer: '#C8FAF0',
        text: '#CDD6F4', textMuted: '#A6ADC8',
        success: '#A6E3A1', successContainer: '#1D3D23', onSuccessContainer: '#CEF7CA',
        warning: '#F9E2AF', error: '#F38BA8', errorContainer: '#5A1F31', onErrorContainer: '#FFD9E3',
      },
      light: {
        bg: '#EFF1F5', surfaceLow: '#E6E9EF', surfaceContainer: '#DCE0E8', surfaceHigh: '#D0D5E0', surfaceHighest: '#C4CAD7',
        outline: '#6C6F85', outlineVariant: '#BCC0CC',
        primary: '#1E66F5', onPrimary: '#FFFFFF', primaryContainer: '#D6E3FD', onPrimaryContainer: '#061D4F',
        secondary: '#8839EF', onSecondary: '#FFFFFF', secondaryContainer: '#EBDCFC', onSecondaryContainer: '#2B0757',
        tertiary: '#177F7B', onTertiary: '#FFFFFF', tertiaryContainer: '#C8F0EE', onTertiaryContainer: '#032927',
        text: '#2E303E', textMuted: '#5C5F77',
        success: '#2A7A2E', successContainer: '#CBEED0', onSuccessContainer: '#092B0C',
        warning: '#9A5900', error: '#C7243D', errorContainer: '#FBDADF', onErrorContainer: '#420711',
      },
    },
    {
      id: 'gruvbox',
      name: 'Gruvbox',
      dark: {
        bg: '#1D2021', surfaceLow: '#242424', surfaceContainer: '#282828', surfaceHigh: '#32302F', surfaceHighest: '#3C3836',
        outline: '#7C6F64', outlineVariant: '#443F3B',
        primary: '#FABD2F', onPrimary: '#291D00', primaryContainer: '#4A3912', onPrimaryContainer: '#FFEAB3',
        secondary: '#D3869B', onSecondary: '#33121C', secondaryContainer: '#4D2B35', onSecondaryContainer: '#FADCE4',
        tertiary: '#8EC07C', onTertiary: '#112A0D', tertiaryContainer: '#264220', onTertiaryContainer: '#C9F0BC',
        text: '#EBDBB2', textMuted: '#BDAE93',
        success: '#B8BB26', successContainer: '#333611', onSuccessContainer: '#EAED9A',
        warning: '#FE8019', error: '#FB4934', errorContainer: '#5C1B14', onErrorContainer: '#FFDAD4',
      },
      light: {
        bg: '#FBF1C7', surfaceLow: '#F2E5BC', surfaceContainer: '#EBDBB2', surfaceHigh: '#E0CE9E', surfaceHighest: '#D5C4A1',
        outline: '#7C6F64', outlineVariant: '#CBB993',
        primary: '#9D5B00', onPrimary: '#FFFFFF', primaryContainer: '#F4DDA6', onPrimaryContainer: '#331B00',
        secondary: '#8F3F71', onSecondary: '#FFFFFF', secondaryContainer: '#EED5E3', onSecondaryContainer: '#380D28',
        tertiary: '#427B58', onTertiary: '#FFFFFF', tertiaryContainer: '#CFE8D8', onTertiaryContainer: '#0C2B18',
        text: '#282828', textMuted: '#504945',
        success: '#5A6B00', successContainer: '#E3E9B5', onSuccessContainer: '#1D2400',
        warning: '#A64600', error: '#B82114', errorContainer: '#F8D4CE', onErrorContainer: '#400804',
      },
    },
    {
      id: 'solarized',
      name: 'Solarized',
      dark: {
        bg: '#00212B', surfaceLow: '#002B36', surfaceContainer: '#073642', surfaceHigh: '#0E4350', surfaceHighest: '#16515E',
        outline: '#586E75', outlineVariant: '#164652',
        primary: '#2AA198', onPrimary: '#002320', primaryContainer: '#0B4747', onPrimaryContainer: '#B8F2EC',
        secondary: '#6C71C4', onSecondary: '#111338', secondaryContainer: '#242954', onSecondaryContainer: '#E0E2FF',
        tertiary: '#268BD2', onTertiary: '#001F36', tertiaryContainer: '#0A3B5C', onTertiaryContainer: '#C5E6FF',
        text: '#EEE8D5', textMuted: '#93A1A1',
        success: '#859900', successContainer: '#283607', onSuccessContainer: '#D7E894',
        warning: '#B58900', error: '#DC322F', errorContainer: '#561819', onErrorContainer: '#FFDAD8',
      },
      light: {
        bg: '#FDF6E3', surfaceLow: '#F5EEDB', surfaceContainer: '#EEE8D5', surfaceHigh: '#E3DCC6', surfaceHighest: '#D8D0B8',
        outline: '#657B83', outlineVariant: '#CCC4AE',
        primary: '#0D7370', onPrimary: '#FFFFFF', primaryContainer: '#CBEAE7', onPrimaryContainer: '#022726',
        secondary: '#4F54A3', onSecondary: '#FFFFFF', secondaryContainer: '#DFE1F7', onSecondaryContainer: '#12153D',
        tertiary: '#196EA8', onTertiary: '#FFFFFF', tertiaryContainer: '#CFE6F7', onTertiaryContainer: '#042338',
        text: '#1A2B30', textMuted: '#4B6066',
        success: '#4B6900', successContainer: '#DDE8B5', onSuccessContainer: '#172400',
        warning: '#8A6300', error: '#B82522', errorContainer: '#F9D6D4', onErrorContainer: '#400807',
      },
    },
    {
      id: 'rosepine',
      name: 'Rosé Pine',
      dark: {
        bg: '#161420', surfaceLow: '#191724', surfaceContainer: '#1F1D2E', surfaceHigh: '#26233A', surfaceHighest: '#312E48',
        outline: '#6E6A86', outlineVariant: '#35314C',
        primary: '#EBBCBA', onPrimary: '#351616', primaryContainer: '#4B2E36', onPrimaryContainer: '#FFE2E0',
        secondary: '#C4A7E7', onSecondary: '#26143D', secondaryContainer: '#3D2D57', onSecondaryContainer: '#F0E3FF',
        tertiary: '#9CCFD8', onTertiary: '#0A2C33', tertiaryContainer: '#1F424A', onTertiaryContainer: '#D2F2F7',
        text: '#E0DEF4', textMuted: '#9F9BB8',
        success: '#7AD0B4', successContainer: '#163B32', onSuccessContainer: '#C4F5E5',
        warning: '#F6C177', error: '#EB6F92', errorContainer: '#561E31', onErrorContainer: '#FFD8E2',
      },
      light: {
        bg: '#FAF4ED', surfaceLow: '#F4ECE2', surfaceContainer: '#EFE6DA', surfaceHigh: '#E6DDD0', surfaceHighest: '#DDD2C3',
        outline: '#797593', outlineVariant: '#D2C8BA',
        primary: '#B4535E', onPrimary: '#FFFFFF', primaryContainer: '#F5D8DB', onPrimaryContainer: '#3F0F16',
        secondary: '#7D5BA6', onSecondary: '#FFFFFF', secondaryContainer: '#EAE0F5', onSecondaryContainer: '#271240',
        tertiary: '#286983', onTertiary: '#FFFFFF', tertiaryContainer: '#CEE7F0', onTertiaryContainer: '#072430',
        text: '#36324A', textMuted: '#5E5978',
        success: '#266E5E', successContainer: '#CBEAE3', onSuccessContainer: '#062921',
        warning: '#9C5B12', error: '#B43255', errorContainer: '#F7D8E0', onErrorContainer: '#400918',
      },
    },
    {
      id: 'monokai',
      name: 'Monokai Pro',
      dark: {
        bg: '#1E1E1C', surfaceLow: '#242422', surfaceContainer: '#2D2A2E', surfaceHigh: '#373439', surfaceHighest: '#423E44',
        outline: '#727072', outlineVariant: '#444046',
        primary: '#FFD866', onPrimary: '#2B2100', primaryContainer: '#4C411E', onPrimaryContainer: '#FFF0B8',
        secondary: '#FF6188', onSecondary: '#3B0714', secondaryContainer: '#52202E', onSecondaryContainer: '#FFD9E2',
        tertiary: '#78DCE8', onTertiary: '#003036', tertiaryContainer: '#18444A', onTertiaryContainer: '#CEF7FC',
        text: '#FCFCFA', textMuted: '#ABABA7',
        success: '#A9DC76', successContainer: '#253B16', onSuccessContainer: '#D5F5B5',
        warning: '#FC9867', error: '#FF6188', errorContainer: '#561A2B', onErrorContainer: '#FFD8E2',
      },
      light: {
        bg: '#FAF9F7', surfaceLow: '#F2F0EC', surfaceContainer: '#EAE7E1', surfaceHigh: '#DFDCD4', surfaceHighest: '#D4D0C7',
        outline: '#73706B', outlineVariant: '#CBC7BE',
        primary: '#9E6300', onPrimary: '#FFFFFF', primaryContainer: '#F8E3B5', onPrimaryContainer: '#321C00',
        secondary: '#C82353', onSecondary: '#FFFFFF', secondaryContainer: '#FADCE4', onSecondaryContainer: '#420517',
        tertiary: '#0C7787', onTertiary: '#FFFFFF', tertiaryContainer: '#CBEFF5', onTertiaryContainer: '#02262C',
        text: '#22211F', textMuted: '#54524E',
        success: '#3E7318', successContainer: '#D4ECC2', onSuccessContainer: '#112904',
        warning: '#A64B00', error: '#C82353', errorContainer: '#FADCE4', onErrorContainer: '#420517',
      },
    },
    {
      id: 'retro',
      name: 'Terminal Retro',
      dark: { bg: '#040805', surfaceLow: '#08100A', surfaceContainer: '#0D1910', surfaceHigh: '#132417', surfaceHighest: '#1A3120', outline: '#2D6B3C', outlineVariant: '#1A3B22', primary: '#39FF14', onPrimary: '#021F04', primaryContainer: '#103818', onPrimaryContainer: '#C8FFD0', secondary: '#FFB000', onSecondary: '#261700', secondaryContainer: '#3E2908', onSecondaryContainer: '#FFE4A8', tertiary: '#00E5A3', onTertiary: '#00241A', tertiaryContainer: '#0A3D2F', onTertiaryContainer: '#C2FFF0', text: '#D8FFE0', textMuted: '#78B886', success: '#39FF14', successContainer: '#0F3616', onSuccessContainer: '#C8FFD0', warning: '#FFB000', error: '#FF5555', errorContainer: '#471212', onErrorContainer: '#FFD8D8' },
      light: { bg: '#F1F5EC', surfaceLow: '#E8EFE0', surfaceContainer: '#DFEAD4', surfaceHigh: '#D4E2C6', surfaceHighest: '#C8D9B8', outline: '#4E6E52', outlineVariant: '#B8CCB0', primary: '#0A6E26', onPrimary: '#FFFFFF', primaryContainer: '#C7F0D0', onPrimaryContainer: '#02260B', secondary: '#9E5A00', onSecondary: '#FFFFFF', secondaryContainer: '#F7E2B8', onSecondaryContainer: '#2F1800', tertiary: '#006D5B', onTertiary: '#FFFFFF', tertiaryContainer: '#C5ECE4', onTertiaryContainer: '#00241D', text: '#0E2414', textMuted: '#3B5C43', success: '#0A6E26', successContainer: '#C7F0D0', onSuccessContainer: '#02260B', warning: '#9E5A00', error: '#B3261E', errorContainer: '#F9DEDC', onErrorContainer: '#410E0B' },
    },
  ];

  const byId = (id) => THEMES.find((t) => t.id === id) || THEMES[0];

  function apply(themeId, light) {
    const theme = byId(themeId);
    const palette = light ? theme.light : theme.dark;
    const vars = makeVars(palette, light);
    const root = document.documentElement.style;
    for (const [k, v] of Object.entries(vars)) root.setProperty(k, v);
    return palette;
  }

  return { list: () => THEMES, byId, apply };
})();
