function otbToggleLang() {
  var root = document.documentElement;
  var next = root.dataset.lang === 'zh' ? 'en' : 'zh';
  root.dataset.lang = next;
  root.lang = next === 'zh' ? 'zh-CN' : 'en';
  try { localStorage.setItem('otb-lang', next); } catch (e) {}
}

function otbSubmitGuestbook(event) {
  event.preventDefault();
  var form = event.target;
  var status = document.getElementById('gb-status');
  var zh = document.documentElement.dataset.lang === 'zh';
  var data = {};
  ['nickname', 'message', 'type', 'frequency', 'region', 'website'].forEach(function (k) {
    data[k] = form.elements[k] ? form.elements[k].value : '';
  });
  var tokenField = form.querySelector('[name="cf-turnstile-response"]');
  data.token = tokenField ? tokenField.value : '';
  if (!data.token) {
    status.textContent = zh ? '请稍等人机验证完成后再提交。' : 'Please wait for the verification to finish, then send again.';
    return false;
  }
  var button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  status.textContent = zh ? '正在提交…' : 'Sending…';
  fetch(form.dataset.api, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(data)
  }).then(function (r) { return r.json(); }).then(function (r) {
    if (r.ok) {
      form.reset();
      status.textContent = zh ? '谢谢你的留言！审核通过后会出现在留言墙上，通常在一周内。'
                              : 'Thank you! Your message will appear on the wall after review, usually within a week.';
    } else {
      status.textContent = zh ? '提交没有成功，请稍后再试。' : 'Sorry, that did not go through. Please try again later.';
    }
  }).catch(function () {
    status.textContent = zh ? '网络出了点问题，请稍后再试。' : 'Network problem. Please try again later.';
  }).finally(function () {
    button.disabled = false;
    if (window.turnstile) { try { window.turnstile.reset(); } catch (e) {} }
  });
  return false;
}
