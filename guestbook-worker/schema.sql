-- Open Tea Bridge guestbook (Cloudflare D1)
-- No IP addresses, emails or other personal identifiers are stored.

CREATE TABLE IF NOT EXISTS messages (
  id                 INTEGER PRIMARY KEY AUTOINCREMENT,
  created_at         TEXT NOT NULL,              -- ISO date-time (UTC)
  nickname           TEXT NOT NULL,
  message            TEXT NOT NULL,              -- original text, never edited except personal-info removal
  type               TEXT,                       -- website | question | tasting | other
  region             TEXT,
  frequency          TEXT,                       -- often | sometimes | new
  lang               TEXT NOT NULL DEFAULT 'en', -- language of the original: en | zh
  status             TEXT NOT NULL DEFAULT 'pending', -- pending | approved | rejected
  translation        TEXT,                       -- reviewed translation into the other language
  reply              TEXT,                       -- founder's reply (usually Chinese)
  reply_translation  TEXT,                       -- reviewed English version of the reply
  reply_lang         TEXT DEFAULT 'zh',
  source             TEXT NOT NULL DEFAULT 'web', -- web | wechat | email
  reviewed_at        TEXT
);

CREATE INDEX IF NOT EXISTS idx_messages_status ON messages (status, created_at);
