#!/usr/bin/env python3
"""Build the Open Tea Bridge website from content/*.md into dist/.

No dependencies beyond the Python standard library.
Usage: python3 build.py
"""
import html
import os
import re
import shutil

ROOT = os.path.dirname(os.path.abspath(__file__))
CONTENT = os.path.join(ROOT, "content")
ASSETS = os.path.join(ROOT, "assets")
DIST = os.path.join(ROOT, "dist")
REPO_URL = "https://github.com/openteabridge/open-tea-bridge"
EMAIL = "hello@openteabridge.org"

# Guestbook settings. Leave TURNSTILE_SITEKEY empty until the service is deployed:
# the page then shows the wall and a "coming soon" note instead of the form.
GUESTBOOK_API = "https://api.openteabridge.org/api/guestbook"
TURNSTILE_SITEKEY = "0x4AAAAAAGf-0dIkosymcpPa"

# Set OTB_MIRROR=1 to build the mainland-China mirror: static content only, no guestbook.
MIRROR = os.environ.get("OTB_MIRROR") == "1"


# ---------------------------------------------------------------- markdown

def inline(text):
    """Convert inline markdown (code, bold, italic, links) to HTML."""
    text = html.escape(text, quote=False)
    codes = []

    def keep_code(m):
        codes.append("<code>" + m.group(1) + "</code>")
        return "\x00%d\x00" % (len(codes) - 1)

    text = re.sub(r"`([^`]+)`", keep_code, text)

    def link(m):
        label, url = m.group(1), m.group(2)
        if "｜" in label:
            a, _, b = label.partition("｜")
            label = '<span class="lang-en">%s</span><span class="lang-zh">%s</span>' % (a.strip(), b.strip())
        url = url.replace('"', "%22")
        if url.startswith("http"):
            return '<a href="%s" target="_blank" rel="noopener">%s</a>' % (url, label)
        return '<a href="%s">%s</a>' % (url, label)

    text = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", text)
    text = re.sub(r"\x00(\d+)\x00", lambda m: codes[int(m.group(1))], text)
    return text


def md(source):
    """Convert a small, safe subset of markdown to HTML."""
    lines = source.split("\n")
    out, para, i = [], [], 0

    def flush():
        if para:
            out.append("<p>" + "<br>".join(inline(p) for p in para) + "</p>")
            para.clear()

    while i < len(lines):
        line = lines[i].rstrip()
        s = line.strip()
        if not s:
            flush(); i += 1; continue
        if s == "---":
            flush(); out.append("<hr>"); i += 1; continue
        m = re.match(r"^(#{1,6})\s+(.*)$", s)
        if m:
            flush()
            n = len(m.group(1))
            out.append("<h%d>%s</h%d>" % (n, inline(m.group(2)), n))
            i += 1; continue
        if s.startswith(">"):
            flush()
            quote = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                quote.append(lines[i].strip()[1:].strip()); i += 1
            out.append("<blockquote>" + "<br>".join(inline(q) for q in quote) + "</blockquote>")
            continue
        if s.startswith("|"):
            flush()
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(lines[i].strip()); i += 1
            cells = lambda r: [c.strip() for c in r.strip("|").split("|")]
            head = cells(rows[0])
            body = [cells(r) for r in rows[2:]] if len(rows) > 1 else []
            t = ["<div class=\"table\"><table><thead><tr>"]
            t += ["<th>%s</th>" % inline(c) for c in head]
            t.append("</tr></thead><tbody>")
            for r in body:
                t.append("<tr>" + "".join("<td>%s</td>" % inline(c) for c in r) + "</tr>")
            t.append("</tbody></table></div>")
            out.append("".join(t))
            continue
        if re.match(r"^[-*]\s+", s) or re.match(r"^\d+\.\s+", s):
            flush()
            ordered = bool(re.match(r"^\d+\.\s+", s))
            items = []
            while i < len(lines):
                t = lines[i].strip()
                m2 = re.match(r"^(?:[-*]|\d+\.)\s+(.*)$", t)
                if not m2:
                    break
                items.append("<li>%s</li>" % inline(m2.group(1))); i += 1
            tag = "ol" if ordered else "ul"
            out.append("<%s>%s</%s>" % (tag, "".join(items), tag))
            continue
        para.append(s); i += 1
    flush()
    return "\n".join(out)


# ---------------------------------------------------------------- content

def read(name):
    with open(os.path.join(CONTENT, name), encoding="utf-8") as f:
        return f.read()


def split_languages(text):
    """Return {'en': ..., 'zh': ...} from a file with '## English' / '## 中文' sections."""
    en = re.search(r"^## English\s*$(.*?)(?=^## 中文\s*$|\Z)", text, re.M | re.S)
    zh = re.search(r"^## 中文\s*$(.*)", text, re.M | re.S)
    clean = lambda s: re.sub(r"\n---\s*$", "", s.strip()).strip()
    return {"en": clean(en.group(1)) if en else "", "zh": clean(zh.group(1)) if zh else ""}


def sections(text):
    """Split markdown into {heading: body} by '### ' headings (in order)."""
    parts = re.split(r"^### (.+)$", text, flags=re.M)
    return [(parts[k].strip(), parts[k + 1].strip()) for k in range(1, len(parts) - 1, 2)]


def parse_journal(text):
    entries, upcoming = [], ""
    for block in re.split(r"\n---\n", text):
        block = block.strip()
        m = re.search(r"^## (.+)$", block, re.M)
        if not m:
            continue
        title = m.group(1).strip()
        body = block[m.end():].strip()
        if title.lower().startswith("upcoming"):
            upcoming = body
            continue
        topic = re.search(r"\*\*Topic｜主题:\*\*\s*([^·\n]+)", body)
        entries.append({
            "title": title,
            "topic": topic.group(1).strip() if topic else "",
            "body": body,
        })
    return entries, upcoming


def render_entry(e):
    parts = []
    for para in re.split(r"\n\s*\n", e["body"]):
        p = para.strip()
        if not p:
            continue
        if p.startswith("**Topic"):
            tm = re.search(r"主题:\*\*\s*([^·\n]+)", p)
            lm = re.search(r"语言:\*\*\s*(.+)$", p)
            t_en, _, t_zh = (tm.group(1).strip() if tm else "").partition("｜")
            lang = lm.group(1).strip() if lm else ""
            en_l = {"中文": " · Article in Chinese"}.get(lang, "")
            zh_l = {"EN": " · 英文"}.get(lang, "")
            parts.append('<p class="meta"><span class="lang-en">%s%s</span><span class="lang-zh">%s%s</span></p>'
                         % (html.escape(t_en.strip()), en_l, html.escape((t_zh or t_en).strip()), zh_l))
        elif p.startswith("**EN**"):
            parts.append('<div class="lang-en">%s</div>' % md(re.sub(r"^\*\*EN\*\*\s*—\s*", "", p)))
        elif p.startswith("**中文**"):
            parts.append('<div class="lang-zh">%s</div>' % md(re.sub(r"^\*\*中文\*\*\s*—\s*", "", p)))
        else:
            parts.append('<p class="links">%s</p>' % inline(p))
    date, _, rest = e["title"].partition(" · ")
    en_t, _, zh_t = rest.partition("｜")
    head = ('<p class="date">%s</p><h3><span class="lang-en">%s</span><span class="lang-zh">%s</span></h3>'
            % (html.escape(date), inline(en_t), inline(zh_t or en_t)))
    return '<article class="entry">%s%s</article>' % (head, "\n".join(parts))


def bi(en, zh):
    return '<span class="lang-en">%s</span><span class="lang-zh">%s</span>' % (en, zh)



# ---------------------------------------------------------------- guestbook

def parse_guestbook():
    folder = os.path.join(CONTENT, "guestbook")
    if not os.path.isdir(folder):
        return []
    items = []
    for name in sorted(os.listdir(folder)):
        if not re.match(r"^\d{4}-\d{2}\.md$", name):
            continue
        with open(os.path.join(folder, name), encoding="utf-8") as f:
            text = f.read()
        for block in re.split(r"\n---\n", text):
            m = re.search(r"^### (.+)$", block, re.M)
            if not m:
                continue
            item = {"head": m.group(1).strip(), "meta": "", "parts": {}}
            current = None
            for chunk in re.split(r"\n\s*\n", block[m.end():].strip()):
                c = chunk.strip()
                lm = re.match(r"^\*\*(原文|译文|发起人回复|回复译文)｜[^*]+:\*\*\s*(中文|英文)", c)
                if lm:
                    current = lm.group(1)
                    item["parts"][current] = {"lang": "zh" if lm.group(2) == "中文" else "en", "text": ""}
                elif c.startswith("**类型") or c.startswith("**饮茶") or c.startswith("**来源"):
                    item["meta"] = c
                elif current:
                    p = item["parts"][current]
                    p["text"] = (p["text"] + "\n\n" + c).strip()
            items.append(item)
    items.sort(key=lambda i: i["head"].split(" · ")[1] if " · " in i["head"] else "", reverse=True)
    return items


def render_bilingual_text(original, translation):
    """Show the original in its own language; in the other language show the translation."""
    if not original:
        return ""
    o_lang = original["lang"]
    t_lang = "zh" if o_lang == "en" else "en"
    html_o = md(original["text"])
    if translation and translation["text"]:
        note = {"en": "Original (Chinese)", "zh": "原文（英文）"}[t_lang]
        return ('<div class="lang-%s">%s</div><div class="lang-%s">%s<details><summary>%s</summary>%s</details></div>'
                % (o_lang, html_o, t_lang, md(translation["text"]), note, html_o))
    return html_o


def render_message(item):
    parts = item["parts"]
    meta_html = ""
    if item["meta"]:
        bits = []
        for seg in item["meta"].split(" · "):
            v = re.sub(r"^\*\*[^*]+\*\*\s*", "", seg.strip())
            zh, _, en = v.partition("｜")
            bits.append(bi(html.escape(en or zh), html.escape(zh)))
        meta_html = '<p class="meta">%s</p>' % " · ".join(bits)
    body = render_bilingual_text(parts.get("原文"), parts.get("译文"))
    reply = ""
    if parts.get("发起人回复"):
        reply = ('<div class="reply"><p class="reply-label">%s</p>%s</div>'
                 % (bi("Founder's reply", "发起人回复"),
                    render_bilingual_text(parts.get("发起人回复"), parts.get("回复译文"))))
    return ('<article class="entry message"><p class="date">%s</p>%s%s%s</article>'
            % (html.escape(item["head"]), meta_html, body, reply))


GUESTBOOK_FORM = """
<form class="guestbook-form" id="gb-form" onsubmit="return otbSubmitGuestbook(event)" data-api="{api}">
  <label>{l_nick} <span class="req">*</span><input name="nickname" maxlength="20" required></label>
  <label>{l_msg} <span class="req">*</span><textarea name="message" maxlength="500" rows="5" required></textarea></label>
  <div class="form-row">
    <label>{l_type}<select name="type"><option value="">—</option>
      <option value="website">{o_site}</option><option value="question">{o_q}</option>
      <option value="tasting">{o_taste}</option><option value="other">{o_other}</option></select></label>
    <label>{l_freq}<select name="frequency"><option value="">—</option>
      <option value="often">{o_often}</option><option value="sometimes">{o_some}</option><option value="new">{o_new}</option></select></label>
  </div>
  <label>{l_region}<input name="region" maxlength="40"></label>
  <input name="website" class="hp" tabindex="-1" autocomplete="off" aria-hidden="true">
  <div class="cf-turnstile" data-sitekey="{sitekey}"></div>
  <p class="notice">{notice}</p>
  <button type="submit">{l_send}</button>
  <p class="form-status" id="gb-status" aria-live="polite"></p>
</form>
<script src="https://challenges.cloudflare.com/turnstile/v0/api.js" async defer></script>
"""


def guestbook_body():
    if TURNSTILE_SITEKEY:
        form = GUESTBOOK_FORM.format(
            api=GUESTBOOK_API, sitekey=TURNSTILE_SITEKEY,
            l_nick=bi("Nickname — anything you like", "昵称（随便起）"),
            l_msg=bi("Your message", "留言"),
            l_type=bi("Type (optional)", "留言类型（选填）"),
            l_freq=bi("How often do you drink tea? (optional)", "你平时喝茶吗？（选填）"),
            l_region=bi("Where are you from? (optional, city or country)", "来自哪里（选填，写到城市或国家即可）"),
            o_site="About the site / 对网站的看法", o_q="A question about tea / 关于茶的问题",
            o_taste="Tasting notes / 品饮感受", o_other="Other / 其他",
            o_often="Often / 经常喝", o_some="Sometimes / 偶尔喝", o_new="Just starting / 刚开始接触",
            notice=bi("After review, your message may be shown on this website and in the Open Tea Bridge GitHub repository, "
                      "shared under CC BY 4.0. Please do not include phone numbers, addresses or other personal information. "
                      "To have a message removed, write to %s." % EMAIL,
                      "留言经审核后会公开展示在本网站和茶桥的 GitHub 仓库中，并以 CC BY 4.0（知识共享署名 4.0）许可共享。"
                      "请不要填写电话、地址等个人信息。如需删除你的留言，请写信给 %s。" % EMAIL),
            l_send=bi("Send", "提交留言"),
        )
    else:
        form = '<p class="notice">%s</p>' % bi("The message form is coming soon.", "留言功能即将开放。")
    intro = two("<p>Leave a note for Open Tea Bridge — what you think of the site, a question about tea, or how a tea tasted to you. "
                "Every message is read and reviewed before it appears here.</p>",
                "<p>欢迎给茶桥留言：对网站的看法、关于茶的问题，或者一杯茶给你的感受。每条留言都会经过阅读和审核后再显示在这里。</p>")
    items = parse_guestbook()
    wall = "\n".join(render_message(i) for i in items) if items else \
        '<p class="notice">%s</p>' % bi("No messages yet — be the first!", "还没有留言，欢迎做第一个留言的人！")
    talk = '<p class="talk-note">%s</p>' % bi(
        'Want a longer conversation? Join <a href="%s" target="_blank" rel="noopener">Tea Talk</a>: '
        'iced or hot, bitter or sweet, and more.' % TALK_URL,
        '想聊得更深入？欢迎来<a href="%s" target="_blank" rel="noopener">茶话</a>讨论区：冰着喝还是热着喝、苦还是甜……' % TALK_URL)
    return intro + talk + form + '<h2>%s</h2>' % bi("Messages", "留言") + wall


# ---------------------------------------------------------------- tea talk

# Open questions in the "Tea Talk 茶话" category of GitHub Discussions.
# (discussion number, emoji, English hook, Chinese hook)
TEA_TALK = [
    (7, "🧊☕", "Iced or hot? How do you drink your tea?", "茶，冰着喝还是热着喝？"),
    (8, "😖➡️😋", "Is bitterness a flaw, or the point?", "茶的苦，是缺点还是灵魂？"),
    (9, "🍯🍋", "Sugar, milk, ice, lemon: what goes in your cup?", "加糖、加奶、加冰：你的茶里放什么？"),
    (10, "🔄", "The crossover challenge: try the other side for one cup", "换个喝法挑战：喝一杯“对面”的茶"),
    (11, "🍃", "One leaf, many teas: green, black and white from the same plant", "一片叶子，六种茶"),
    (12, "🌱", "Same tea, different cultivar: can you taste the difference?", "同一种茶，不同品种，味道差多少？"),
    (13, "🫖", "Tea and health: what does the science really say?", "茶与健康：科学到底怎么说？"),
    (14, "😴", "Sensitive to caffeine? Share your tea tricks", "怕喝茶睡不着？分享你的小窍门"),
    (15, "⏳", "One minute, one hour, one month, a lifetime: what does tea mean to you?", "一分钟、一小时、一个月、一辈子：茶对你意味着什么？"),
    (16, "🍵", "Matcha mania: why is everyone drinking it?", "抹茶为什么在全世界这么火？"),
    (17, "🧃", "Loose leaf, tea bag, bottle or powder: how do you take your tea?", "散茶、茶包、瓶装、粉末：你以什么形式喝茶？"),
    (18, "🫖", "One mug all day, a clay pot, or a gaiwan? How do you brew?", "一个杯子泡一天、紫砂壶、还是盖碗？"),
    (19, "💧", "Which water do you brew with? Does altitude change your tea?", "你用什么水泡茶？海拔会影响泡茶吗？"),
    (21, "🤖", "Should AI brew your tea? Tea machines, sensors and parameters", "AI 该不该帮你泡茶？泡茶机、传感器和参数"),
]
TALK_URL = REPO_URL + "/discussions/categories/tea-talk-%E8%8C%B6%E8%AF%9D"
START_HERE = 20                       # "New to tea? Start here" discussion
FEATURED = [21, 10, 7, 8, 13, 16]     # shown on the home page; the rest live on talk.html


def talk_cards(numbers=None):
    return "".join(
        '<a class="talk-card" href="%s/discussions/%d" target="_blank" rel="noopener">'
        '<span class="talk-emoji">%s</span><span class="talk-q">%s</span></a>'
        % (REPO_URL, n, emoji, bi(html.escape(en), html.escape(zh)))
        for n, emoji, en, zh in (TEA_TALK if numbers is None else
                                 sorted((t for t in TEA_TALK if t[0] in numbers), key=lambda t: numbers.index(t[0]))))


def talk_start_here():
    return ('<p class="talk-start"><a href="%s/discussions/%d" target="_blank" rel="noopener">%s</a></p>'
            % (REPO_URL, START_HERE,
               bi("👋 New to tea? Start here: it can be as simple as one mug →",
                  "👋 第一次来？从这里开始：喝茶可以很简单 →")))


def talk_note():
    return two('<p class="talk-note">Conversations happen on GitHub Discussions (a free GitHub account is needed to reply). '
               'You can also leave a note on the <a href="guestbook.html">Guestbook</a>.</p>',
               '<p class="talk-note">讨论在 GitHub 的讨论区进行（回复需要一个免费的 GitHub 账号）。'
               '%s</p>' % ('打不开 GitHub 的朋友，欢迎在作者公众号的文章下留言，精选内容会整理到这里。' if MIRROR
                           else '也可以直接在<a href="guestbook.html">留言墙</a>留言。'))


def tea_talk_section():
    intro = two("<p>There is no right way to drink tea. Pick a question, share how you drink it, "
                "and read how people on the other side of the Pacific do it.</p>",
                "<p>喝茶没有标准答案。挑一个话题，说说你的喝法，也看看太平洋另一边的人怎么喝。</p>")
    return ('<section class="tea-talk"><h2>%s</h2>%s%s<div class="talk-grid">%s</div>%s'
            '<p><a class="more" href="talk.html">%s</a> · <a class="more" href="participate.html">%s</a></p></section>'
            % (bi("Tea Talk: join the conversation", "茶话：一起聊聊"), intro, talk_start_here(),
               talk_cards(FEATURED), talk_note(),
               bi("All %d Tea Talk topics →" % len(TEA_TALK), "查看全部 %d 个茶话 →" % len(TEA_TALK)),
               bi("What do you get for taking part? →", "参与能得到什么？→")))


def tea_talk_page():
    intro = two("<p>Open questions about how the world drinks tea. Every topic is bilingual; reply in English or Chinese.</p>",
                "<p>关于世界各地怎么喝茶的开放话题。每个话题都是中英双语，用中文或英文回复都可以。</p>")
    return (intro + talk_start_here() + '<div class="talk-grid">%s</div>' % talk_cards() + talk_note()
            + '<p><a class="more" href="%s" target="_blank" rel="noopener">%s</a></p>'
            % (TALK_URL, bi("Open Tea Talk on GitHub →", "去 GitHub 上的茶话讨论区 →")))


def talk_strip(filename):
    """A thin invitation to Tea Talk shown under the header on every other page."""
    if filename in ("index.html", "talk.html"):
        return ""
    return ('<div class="talk-strip"><div class="wrap"><a href="talk.html">%s</a></div></div>'
            % bi("💬 Tea Talk: iced or hot, bitter or sweet? Tell us how you drink tea →",
                 "💬 茶话：冰着喝还是热着喝？苦还是甜？来说说你怎么喝茶 →"))


# ---------------------------------------------------------------- layout

NAV = [
    ("index.html", "Home", "首页"),
    ("talk.html", "💬 Tea Talk", "💬 茶话"),
    ("participate.html", "Take Part", "参与"),
    ("journal.html", "Journal", "研究日志"),
    ("markets.html", "Markets", "全球市场"),
    ("roadmap.html", "Roadmap", "路线图"),
    ("guestbook.html", "Guestbook", "留言墙"),
    ("about.html", "About", "关于"),
]


def page(filename, title_en, title_zh, body):
    nav = "".join(
        '<a href="%s"%s>%s</a>' % (href, ' class="active"' if href == filename else "", bi(en, zh))
        for href, en, zh in NAV
        if not (MIRROR and href == "guestbook.html")
    )
    # The mainland-China mirror opens in Chinese; the main site opens in English.
    html_tag = '<html lang="zh-CN" data-lang="zh">' if MIRROR else '<html lang="en" data-lang="en">'
    return """<!DOCTYPE html>
{html_tag}
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · Open Tea Bridge 茶桥</title>
<meta name="description" content="Open Tea Bridge (茶桥): an open research and community project rooted in Chinese tea culture, tea science and the tea industry.">
<link rel="stylesheet" href="style.css">
<script>try{{var l=new URLSearchParams(location.search).get('lang')||localStorage.getItem('otb-lang');if(l==='zh'||l==='en'){{document.documentElement.dataset.lang=l;document.documentElement.lang=l==='zh'?'zh-CN':'en';}}}}catch(e){{}}</script>
</head>
<body>
<header class="site-header">
  <div class="wrap header-inner">
    <a class="brand" href="index.html"><span class="leaf">❦</span> Open Tea Bridge <span class="brand-zh">茶桥</span></a>
    <button class="menu-toggle" aria-label="Menu" onclick="document.body.classList.toggle('nav-open')">☰</button>
    <nav class="site-nav">{nav}</nav>
    <button class="lang-toggle" onclick="otbToggleLang()"><span class="lang-en">中文</span><span class="lang-zh">English</span></button>
  </div>
</header>
{strip}
<main class="wrap">
<h1 class="page-title">{h1}</h1>
{body}
</main>
<footer class="site-footer">
  <div class="wrap footer-inner">
    <p><strong>Open Tea Bridge · 茶桥</strong><br>{slogan}</p>
    <p><a href="mailto:{email}">{email}</a> · <a href="{repo}" target="_blank" rel="noopener">GitHub</a> · {license}</p>
  </div>
</footer>
<script src="site.js"></script>
</body>
</html>
""".format(
        title=html.escape(title_en), h1=bi(title_en, title_zh), body=body, nav=nav, html_tag=html_tag, strip=talk_strip(filename),
        email=EMAIL, repo=REPO_URL,
        slogan=bi("Rooted in China. Open to the World. Growing Together.", "植根中国，开放世界，共同成长。"),
        license=bi('Content licensed <a href="%s/blob/main/LICENSE" target="_blank" rel="noopener">CC BY 4.0</a>' % REPO_URL,
                   '内容采用 <a href="%s/blob/main/LICENSE" target="_blank" rel="noopener">CC BY 4.0</a> 许可' % REPO_URL),
    )


def two(en_html, zh_html):
    return '<div class="lang-en">%s</div><div class="lang-zh">%s</div>' % (en_html, zh_html)


# ---------------------------------------------------------------- pages

def build():
    if os.path.exists(DIST):
        shutil.rmtree(DIST)
    os.makedirs(DIST)
    for f in os.listdir(ASSETS):
        shutil.copy(os.path.join(ASSETS, f), DIST)

    about = split_languages(read("about.md"))
    roadmap = split_languages(read("roadmap.md"))
    entries, upcoming = parse_journal(read("journal.md"))

    about_sec = {lang: sections(about[lang]) for lang in ("en", "zh")}
    get = lambda lang, i: about_sec[lang][i][1] if len(about_sec[lang]) > i else ""

    upcoming_html = ""
    if upcoming:
        items = []
        for line in upcoming.splitlines():
            line = line.strip().lstrip("-").strip()
            if not line:
                continue
            m = re.match(r"^(\*\*[^*]+\*\*)\s*—\s*(.*)$", line)
            date, rest = (m.group(1), m.group(2)) if m else ("", line)
            en, _, zh = rest.partition("｜")
            prefix = date + " — " if date else ""
            items.append("<li>%s</li>" % bi(inline(prefix + en.strip()), inline(prefix + (zh.strip() or en.strip()))))
        upcoming_html = ('<section class="upcoming"><h2>%s</h2><ul>%s</ul></section>'
                         % (bi("Upcoming", "即将进行"), "".join(items)))

    # Home
    strip_slogan = lambda t: re.sub(r"^\*\*[^\n]+\*\*\s*\n", "", t.strip())
    hero = ('<section class="hero"><p class="slogan">%s</p>%s</section>'
            % (bi("Rooted in China. Open to the World. Growing Together.", "植根中国，开放世界，共同成长。"),
               two(md(strip_slogan(get("en", 0))), md(strip_slogan(get("zh", 0))))))
    values = '<section class="values"><h2>%s</h2>%s</section>' % (
        bi("Our Values", "我们的价值观"), two(md(get("en", 1)), md(get("zh", 1))))
    latest = '<section><h2>%s</h2>%s<p><a class="more" href="journal.html">%s</a></p></section>' % (
        bi("Latest from the Journal", "最新研究日志"),
        "\n".join(render_entry(e) for e in entries[:3]),
        bi("All journal entries →", "查看全部日志 →"))
    home_body = tea_talk_section() + hero + values + upcoming_html + latest
    pages = {"index.html": ("Open Tea Bridge", "茶桥", home_body)}

    pages["journal.html"] = ("Research Journal", "研究日志",
                             "\n".join(render_entry(e) for e in entries) + upcoming_html)

    markets = [e for e in entries if "Global Markets" in e["topic"]]
    intro = two("<p>Articles and study notes on the U.S. and global tea markets. Most articles are in Chinese.</p>",
                "<p>关于美国和全球茶叶市场的文章与学习笔记。</p>")
    pages["markets.html"] = ("Global Markets", "全球市场",
                             intro + "\n".join(render_entry(e) for e in markets))

    pages["talk.html"] = ("Tea Talk", "茶话", tea_talk_page())
    participate = split_languages(read("participate.md"))
    participate_html = two(md(participate["en"]), md(participate["zh"]))
    if MIRROR:  # the mirror has no guestbook page; point to the main site instead
        participate_html = participate_html.replace('href="guestbook.html"', 'href="https://openteabridge.org/guestbook.html"')
    pages["participate.html"] = ("Take Part", "参与茶桥", participate_html)
    pages["roadmap.html"] = ("Roadmap", "路线图", two(md(roadmap["en"]), md(roadmap["zh"])))
    pages["about.html"] = ("About", "关于", two(md(about["en"]), md(about["zh"])))
    if not MIRROR:
        pages["guestbook.html"] = ("Guestbook", "留言墙", guestbook_body())

    for fn, (en, zh, body) in pages.items():
        with open(os.path.join(DIST, fn), "w", encoding="utf-8") as f:
            f.write(page(fn, en, zh, body))
    print("Built %d pages into %s" % (len(pages), DIST))


if __name__ == "__main__":
    build()
