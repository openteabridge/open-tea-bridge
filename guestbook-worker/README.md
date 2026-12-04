# Guestbook service｜留言墙后台

A small Cloudflare Worker that receives guestbook messages from openteabridge.org, keeps them in a D1 database for review, and exports approved messages as markdown for `content/guestbook/`.

一个运行在 Cloudflare Workers 上的小服务：接收网站留言，存入 D1 数据库等待审核，并把审核通过的留言导出为 Markdown，存进仓库的 `content/guestbook/`。

## How it works｜运行方式

1. A visitor submits the form on the Guestbook page. Cloudflare Turnstile checks that it is a person; a hidden field catches simple bots. **No IP address, e-mail or other identifier is stored.**
2. The message is saved as `pending`. Nothing is shown publicly yet.
3. The maintainer opens `https://api.openteabridge.org/admin` (protected by Cloudflare Access), reviews each message, removes any personal information, approves or rejects it, adds an AI-drafted and human-checked translation, and optionally replies.
4. Approved messages are exported as markdown into `content/guestbook/YYYY-MM.md`. The website rebuilds automatically and shows them on the Guestbook page.

Review rule: content unrelated to tea or to this project is not published. Apart from removing personal information, messages are published exactly as written.

审核规则：与茶、与本项目无关的内容不予公开；除删除个人信息外，留言原文一字不改。

## Setup｜部署

1. Create a D1 database `otb-guestbook` and run `schema.sql`.
2. Create a Turnstile widget for `openteabridge.org`; put the **site key** into `TURNSTILE_SITEKEY` in `build.py` and the **secret key** into the Worker secret `TURNSTILE_SECRET`.
3. Deploy the Worker (`wrangler deploy`, or paste `src/index.js` in the dashboard) with the bindings in `wrangler.toml`.
4. Protect `api.openteabridge.org/admin*` with a Cloudflare Access application that only allows the maintainer's e-mail.
