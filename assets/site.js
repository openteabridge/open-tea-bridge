function otbToggleLang() {
  var root = document.documentElement;
  var next = root.dataset.lang === 'zh' ? 'en' : 'zh';
  root.dataset.lang = next;
  root.lang = next === 'zh' ? 'zh-CN' : 'en';
  try { localStorage.setItem('otb-lang', next); } catch (e) {}
}
