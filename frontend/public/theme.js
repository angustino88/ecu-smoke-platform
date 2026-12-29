// Before the page is drawn, so that it does not flash in the wrong colors
try {
  const theme = localStorage.getItem('theme')
  if (theme === 'light' || theme === 'dark') document.documentElement.dataset.theme = theme
} catch { /* the browser keeps nothing: the setting of the system counts */ }
