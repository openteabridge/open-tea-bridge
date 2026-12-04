/**
 * Open Tea Bridge guestbook — Cloudflare Worker
 *
 * Public:
 *   POST /api/guestbook            submit a message (goes to "pending")
 *
 * Admin: API calls need the private ADMIN_KEY (header x-admin-key), or a
 * Cloudflare Access login whose e-mail is listed in ADMIN_EMAIL.
 *   GET  /admin                    review page
 *   GET  /admin/api/messages?status=pending|approved|rejected
 *   POST /admin/api/translate      {text, from, to} -> AI draft translation
 *   POST /admin/api/update         {id, status, message, translation, reply, reply_translation}
 *   POST /admin/api/import         {nickname, message, lang, source, ...} add a WeChat/email message
 *   GET  /admin/api/export?month=YYYY-MM   approved messages as markdown for content/guestbook/
 *
 * Bindings (wrangler.toml): DB (D1), AI (Workers AI)
 * Variables: ADMIN_EMAIL, ALLOWED_ORIGINS (comma separated)
 * Secrets:   TURNSTILE_SECRET, ADMIN_KEY
 *
 * Privacy: no IP address, e-mail or other identifier is stored.
 */

const LIMITS = { nickname: 20, message: 500, region: 40 };
const TYPES = ["website", "question", "tasting", "other"];
const FREQ = ["often", "sometimes", "new"];
const MAX_PENDING = 500;

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    try {
      if (url.pathname === "/api/guestbook") return await submit(request, env);
      if (url.pathname === "/admin" || url.pathname === "/admin/") {
        // The page itself holds no data; every data call below is checked.
        return new Response(ADMIN_HTML, { headers: { "content-type": "text/html; charset=utf-8", "x-robots-tag": "noindex" } });
      }
      if (url.pathname.startsWith("/admin/")) {
        if (!(await isAdmin(request, env))) return json({ ok: false, error: "forbidden" }, 403);
        return await admin(request, env, url);
      }
      return new Response("Not found", { status: 404 });
    } catch (err) {
      return json({ ok: false, error: "server_error" }, 500);
    }
  },
};

// ------------------------------------------------------------------ public

function cors(request, env) {
  const origin = request.headers.get("Origin") || "";
  const allowed = (env.ALLOWED_ORIGINS || "").split(",").map((s) => s.trim()).filter(Boolean);
  const h = { "Access-Control-Allow-Methods": "POST, OPTIONS", "Access-Control-Allow-Headers": "content-type", "Vary": "Origin" };
  if (allowed.includes(origin)) h["Access-Control-Allow-Origin"] = origin;
  return h;
}

async function submit(request, env) {
  const headers = cors(request, env);
  if (request.method === "OPTIONS") return new Response(null, { status: 204, headers });
  if (request.method !== "POST") return json({ ok: false, error: "method" }, 405, headers);

  let body;
  try { body = await request.json(); } catch { return json({ ok: false, error: "bad_json" }, 400, headers); }

  // Honeypot: real people never fill this hidden field.
  if (body.website) return json({ ok: true }, 200, headers);

  const nickname = clean(body.nickname, LIMITS.nickname);
  const message = clean(body.message, LIMITS.message, true);
  const region = clean(body.region, LIMITS.region);
  const type = TYPES.includes(body.type) ? body.type : null;
  const frequency = FREQ.includes(body.frequency) ? body.frequency : null;
  if (!nickname || !message) return json({ ok: false, error: "missing" }, 400, headers);

  // Turnstile check (no IP is sent or stored).
  const ok = await verifyTurnstile(body.token, env);
  if (!ok) return json({ ok: false, error: "captcha" }, 400, headers);

  const pending = await env.DB.prepare("SELECT COUNT(*) AS n FROM messages WHERE status = 'pending'").first();
  if (pending && pending.n >= MAX_PENDING) return json({ ok: false, error: "busy" }, 503, headers);

  const lang = /[一-鿿]/.test(message) ? "zh" : "en";
  await env.DB.prepare(
    "INSERT INTO messages (created_at, nickname, message, type, region, frequency, lang, status, source) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', 'web')"
  ).bind(new Date().toISOString(), nickname, message, type, region, frequency, lang).run();

  return json({ ok: true }, 200, headers);
}

async function verifyTurnstile(token, env) {
  if (!env.TURNSTILE_SECRET) return false;
  if (!token || typeof token !== "string") return false;
  const form = new FormData();
  form.append("secret", env.TURNSTILE_SECRET);
  form.append("response", token);
  const r = await fetch("https://challenges.cloudflare.com/turnstile/v0/siteverify", { method: "POST", body: form });
  const data = await r.json();
  return !!data.success;
}

function clean(v, max, multiline = false) {
  if (typeof v !== "string") return "";
  let s = v.replace(/\r\n?/g, "\n");
  s = multiline ? s.replace(/[^\S\n]+/g, " ").replace(/\n{3,}/g, "\n\n") : s.replace(/\s+/g, " ");
  s = s.replace(/[\u0000-\u0008\u000b-\u001f\u007f]/g, "").trim();
  return [...s].slice(0, max).join("");
}

// ------------------------------------------------------------------ admin

async function isAdmin(request, env) {
  if (adminEmail(request, env)) return true;
  const key = request.headers.get("x-admin-key") || "";
  if (!env.ADMIN_KEY || key.length < 16) return false;
  const enc = new TextEncoder();
  const [a, b] = await Promise.all([
    crypto.subtle.digest("SHA-256", enc.encode(key)),
    crypto.subtle.digest("SHA-256", enc.encode(env.ADMIN_KEY)),
  ]);
  const x = new Uint8Array(a), y = new Uint8Array(b);
  let diff = 0;
  for (let i = 0; i < x.length; i++) diff |= x[i] ^ y[i];
  return diff === 0;
}

function adminEmail(request, env) {
  // Set by Cloudflare Access only when the request passed the Access login.
  const email = (request.headers.get("Cf-Access-Authenticated-User-Email") || "").toLowerCase();
  const allowed = (env.ADMIN_EMAIL || "").toLowerCase().split(",").map((s) => s.trim()).filter(Boolean);
  return email && allowed.includes(email) ? email : null;
}

async function admin(request, env, url) {
  const p = url.pathname;

  if (p === "/admin/api/messages" && request.method === "GET") {
    const status = ["pending", "approved", "rejected"].includes(url.searchParams.get("status"))
      ? url.searchParams.get("status") : "pending";
    const { results } = await env.DB.prepare(
      "SELECT * FROM messages WHERE status = ? ORDER BY created_at DESC LIMIT 200"
    ).bind(status).all();
    return json({ ok: true, messages: results });
  }

  if (p === "/admin/api/translate" && request.method === "POST") {
    const { text, from, to } = await request.json();
    if (!text) return json({ ok: true, text: "" });
    const names = { zh: "chinese", en: "english" };
    const r = await env.AI.run("@cf/meta/m2m100-1.2b", {
      text, source_lang: names[from] || "chinese", target_lang: names[to] || "english",
    });
    return json({ ok: true, text: r.translated_text || "" });
  }

  if (p === "/admin/api/update" && request.method === "POST") {
    const b = await request.json();
    const id = Number(b.id);
    if (!id || !["pending", "approved", "rejected"].includes(b.status)) return json({ ok: false, error: "bad" }, 400);
    await env.DB.prepare(
      "UPDATE messages SET status = ?, message = ?, translation = ?, reply = ?, reply_translation = ?, reviewed_at = ? WHERE id = ?"
    ).bind(
      b.status, clean(b.message, 2000, true), clean(b.translation, 4000, true) || null,
      clean(b.reply, 2000, true) || null, clean(b.reply_translation, 4000, true) || null,
      new Date().toISOString(), id
    ).run();
    return json({ ok: true });
  }

  if (p === "/admin/api/import" && request.method === "POST") {
    const b = await request.json();
    const nickname = clean(b.nickname, LIMITS.nickname);
    const message = clean(b.message, 2000, true);
    if (!nickname || !message) return json({ ok: false, error: "missing" }, 400);
    const source = ["wechat", "email", "web"].includes(b.source) ? b.source : "wechat";
    const lang = /[一-鿿]/.test(message) ? "zh" : "en";
    await env.DB.prepare(
      "INSERT INTO messages (created_at, nickname, message, type, region, frequency, lang, status, source) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)"
    ).bind(
      b.date ? new Date(b.date).toISOString() : new Date().toISOString(), nickname, message,
      TYPES.includes(b.type) ? b.type : null, clean(b.region, LIMITS.region),
      FREQ.includes(b.frequency) ? b.frequency : null, lang, source
    ).run();
    return json({ ok: true });
  }

  if (p === "/admin/api/export" && request.method === "GET") {
    const month = /^\d{4}-\d{2}$/.test(url.searchParams.get("month") || "") ? url.searchParams.get("month") : new Date().toISOString().slice(0, 7);
    const { results } = await env.DB.prepare(
      "SELECT * FROM messages WHERE status = 'approved' AND substr(created_at, 1, 7) = ? ORDER BY created_at ASC"
    ).bind(month).all();
    return new Response(toMarkdown(month, results), { headers: { "content-type": "text/markdown; charset=utf-8" } });
  }

  return json({ ok: false, error: "not_found" }, 404);
}

// ------------------------------------------------------------------ export

const TYPE_LABEL = {
  website: "对网站的看法｜About the site", question: "关于茶的问题｜A question about tea",
  tasting: "品饮感受｜Tasting notes", other: "其他｜Other",
};
const FREQ_LABEL = { often: "经常喝｜Often", sometimes: "偶尔喝｜Sometimes", new: "刚开始接触｜Just starting" };
const SOURCE_LABEL = { web: "", wechat: "来自公众号留言｜From WeChat", email: "来自邮件｜From e-mail" };
const LANG_LABEL = { zh: "中文｜Chinese", en: "英文｜English" };

// Keep user text from being read as structure in the markdown file.
function safe(text) {
  return String(text || "")
    .split("\n")
    .map((l) => l.replace(/^(\s*)#/, "$1＃").replace(/^(\s*)\*\*/, "$1＊＊").replace(/^(\s*)---+\s*$/, "$1——").replace(/^(\s*)>/, "$1＞"))
    .join("\n");
}

function toMarkdown(month, rows) {
  const out = [`# 留言墙｜Guestbook · ${month}`, ""];
  for (const m of rows) {
    const date = m.created_at.slice(0, 10);
    const head = [safe(m.nickname).replace(/\n/g, " "), date, m.region ? safe(m.region) : ""].filter(Boolean).join(" · ");
    const meta = [];
    if (m.type) meta.push(`**类型｜Type:** ${TYPE_LABEL[m.type]}`);
    if (m.frequency) meta.push(`**饮茶｜Tea habit:** ${FREQ_LABEL[m.frequency]}`);
    if (SOURCE_LABEL[m.source]) meta.push(`**来源｜Source:** ${SOURCE_LABEL[m.source]}`);
    const other = m.lang === "zh" ? "en" : "zh";
    out.push("---", "", `### ${head}`, "");
    if (meta.length) out.push(meta.join(" · "), "");
    out.push(`**原文｜Original:** ${LANG_LABEL[m.lang]}`, "", safe(m.message), "");
    if (m.translation) out.push(`**译文｜Translation:** ${LANG_LABEL[other]}（AI 翻译，经审核｜AI-assisted, reviewed）`, "", safe(m.translation), "");
    if (m.reply) out.push(`**发起人回复｜Founder's reply:** ${LANG_LABEL[m.reply_lang || "zh"]}`, "", safe(m.reply), "");
    if (m.reply_translation) out.push(`**回复译文｜Reply translation:** ${LANG_LABEL[(m.reply_lang || "zh") === "zh" ? "en" : "zh"]}（AI 翻译，经审核｜AI-assisted, reviewed）`, "", safe(m.reply_translation), "");
  }
  return out.join("\n").trim() + "\n";
}

// ------------------------------------------------------------------ helpers

function json(obj, status = 200, headers = {}) {
  return new Response(JSON.stringify(obj), { status, headers: { "content-type": "application/json; charset=utf-8", ...headers } });
}

// ------------------------------------------------------------------ admin page

const ADMIN_HTML = `<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>留言审核 · 茶桥</title>
<style>
body{font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;background:#f7f4ec;color:#2b2b2b;margin:0;padding:24px;max-width:900px;margin:auto}
h1{color:#2c4d38;font-weight:500}.tabs button{margin-right:8px}
.card{background:#fffdf8;border:1px solid #ddd8cb;border-radius:6px;padding:16px;margin:14px 0}
.meta{color:#6b6b66;font-size:14px}label{display:block;font-size:13px;color:#6b6b66;margin-top:10px}
textarea{width:100%;min-height:70px;font:inherit;padding:8px;border:1px solid #ddd8cb;border-radius:4px;box-sizing:border-box}
button{font:inherit;padding:6px 14px;border-radius:999px;border:1px solid #3f6b4e;background:#fff;color:#3f6b4e;cursor:pointer}
button.primary{background:#3f6b4e;color:#fff}button.danger{border-color:#a33;color:#a33}
.row{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}.hint{font-size:13px;color:#6b6b66}
pre{white-space:pre-wrap;background:#fff;border:1px solid #ddd8cb;padding:12px}
</style></head><body>
<h1>留言审核</h1>
<p class="hint">规则：与茶、与本项目无关的内容不予公开；留言中的电话、地址等个人信息请替换为“[已删除个人信息]”；其他内容一字不改。</p>
<div class="tabs"><button onclick="load('pending')">待审核</button><button onclick="load('approved')">已通过</button><button onclick="load('rejected')">未通过</button>
<button onclick="exportMonth()">导出本月 Markdown</button><button onclick="logout()">退出</button></div>
<div id="list"></div>
<script>
let KEY='';try{KEY=localStorage.getItem('otb-admin-key')||'';}catch(e){}
function askKey(){KEY=(prompt('请输入管理密钥 Admin key')||'').trim();try{localStorage.setItem('otb-admin-key',KEY);}catch(e){}}
async function api(path,opts={}){opts.headers=Object.assign({'x-admin-key':KEY},opts.headers||{});let r=await fetch(path,opts);if(r.status===403){askKey();opts.headers['x-admin-key']=KEY;r=await fetch(path,opts);}if(r.status===403){document.getElementById('list').innerHTML='<p class="hint">密钥不正确。</p>';throw new Error('forbidden');}return r;}
function logout(){try{localStorage.removeItem('otb-admin-key');}catch(e){}KEY='';document.getElementById('list').innerHTML='<p class="hint">已退出。</p>';}
const TYPE={website:'对网站的看法',question:'关于茶的问题',tasting:'品饮感受',other:'其他'};
const FREQ={often:'经常喝',sometimes:'偶尔喝',new:'刚开始接触'};
const esc=s=>String(s||'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
async function load(status){
  const r=await api('/admin/api/messages?status='+status).then(r=>r.json());
  const box=document.getElementById('list');
  box.innerHTML='<p class="hint">'+r.messages.length+' 条</p>';
  for(const m of r.messages){
    const other=m.lang==='zh'?'en':'zh';
    const d=document.createElement('div');d.className='card';
    d.innerHTML='<div class="meta"><b>'+esc(m.nickname)+'</b> · '+m.created_at.slice(0,10)+(m.region?' · '+esc(m.region):'')+(m.type?' · '+TYPE[m.type]:'')+(m.frequency?' · '+FREQ[m.frequency]:'')+' · 原文：'+(m.lang==='zh'?'中文':'英文')+' · 来源：'+m.source+'</div>'+
      '<label>留言原文（只删除个人信息）</label><textarea data-f="message">'+esc(m.message)+'</textarea>'+
      '<label>译文（'+(other==='zh'?'中文':'英文')+'） <button type="button" data-t="translation">AI 生成草稿</button></label><textarea data-f="translation">'+esc(m.translation)+'</textarea>'+
      '<label>我的回复（中文，可不填）</label><textarea data-f="reply">'+esc(m.reply)+'</textarea>'+
      '<label>回复的英文版 <button type="button" data-t="reply_translation">AI 生成草稿</button></label><textarea data-f="reply_translation">'+esc(m.reply_translation)+'</textarea>'+
      '<div class="row"><button class="primary" data-s="approved">通过</button><button class="danger" data-s="rejected">不通过</button><button data-s="pending">保存为待审核</button></div>';
    const val=f=>d.querySelector('[data-f='+f+']').value;
    d.querySelectorAll('[data-t]').forEach(b=>b.onclick=async()=>{
      const t=b.dataset.t, src=t==='translation'?val('message'):val('reply');
      const from=t==='translation'?m.lang:'zh', to=t==='translation'?other:'en';
      b.textContent='翻译中…';
      const r=await api('/admin/api/translate',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({text:src,from,to})}).then(r=>r.json());
      d.querySelector('[data-f='+t+']').value=r.text||'';b.textContent='AI 生成草稿';
    });
    d.querySelectorAll('[data-s]').forEach(b=>b.onclick=async()=>{
      await api('/admin/api/update',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({id:m.id,status:b.dataset.s,message:val('message'),translation:val('translation'),reply:val('reply'),reply_translation:val('reply_translation')})});
      d.style.opacity=.4;d.querySelector('.row').innerHTML='<span class="hint">已保存：'+b.textContent+'</span>';
    });
    box.appendChild(d);
  }
}
async function exportMonth(){
  const month=prompt('导出哪个月？（格式 2026-12）',new Date().toISOString().slice(0,7));
  if(!month)return;
  const t=await api('/admin/api/export?month='+encodeURIComponent(month)).then(r=>r.text());
  document.getElementById('list').innerHTML='<p class="hint">复制下面的内容，保存到仓库 content/guestbook/'+esc(month)+'.md</p><pre>'+esc(t)+'</pre>';
}
load('pending');
</script></body></html>`;
