# Princess AutoFilter Bot (`DreamXBotz/Auto_Filter_Bot` + 3 MongoDB + MP4 UI)

Upgraded from [DreamXBotz/Auto_Filter_Bot](https://github.com/DreamXBotz/Auto_Filter_Bot) with:

- **3-MongoDB Database Support (`DATABASE_URI`, `DATABASE_URI2`, `DATABASE_URI3`)** — ~1.5 GB total free MongoDB Atlas storage (`512 MB × 3`), automatic spillover at `DB_SIZE_LIMIT_MB` (`407 MB` default), parallel duplicate checks, parallel `asyncio.gather` search (`DB3 → DB2 → DB1`), 3-DB delete/drop support, and 3-DB `/stats` breakdown (`TRIPLE_STATUS_TXT`).
- **Ultra-Fast Speed** — `ULTRA_FAST_MODE=True` by default, `uvloop` (Linux/macOS), LRU compiled regex cache (`maxsize=1024`), bounded versioned TTL search cache (`SEARCH_CACHE_TTL=120`, `O(1)` invalidation on save/delete/drop), and parallel `asyncio.gather` queries across all 3 DBs.
- **Exact MP4 UI & Styled Buttons**:
  - `/start`: IST greeting, `<blockquote>` tip, `⚡ TRENDING | 💎 UPGRADE` (`DANGER`), `🔗 REFER & EARN`, `ℹ️ ABOUT | 📢 UPDATES`
  - Search results: numbered clickable deep-link list (`1. 3.52GB ▸ Title...`), speed badge, `<blockquote>` auto-delete warning, `💎 BUY`, `QUALITY | LANGUAGE | SEASON`, `INFO | SEND ALL (PRIMARY) | TIPS`, `PAGE/BACK | 1/N | NEXT (PRIMARY)`
  - `/help`, `ABOUT` (`MY DETAILS` with `3x MONGO-DB`, `KOYEB`, `V2.1.3`), `UPDATES` (`GROUPS & CHANNELS INFO`), `REFER & EARN` (`SHARE` + `CopyTextButton`), `UPGRADE / PLANS` (`<pre>` table + `PAY / UPGRADE` + `TERMS` + `COPY UPI ID`), `/stats` (`REFRESH` + `CLOSE`)
- **Koyeb Ready** — `Dockerfile` exposing port `8000`, `koyeb.yaml`, and `GET /health` in `plugins/route.py`.

## Koyeb Deployment

1. Connect **`soumen8890/princess-dreamx-bot`** in [app.koyeb.com](https://app.koyeb.com) → **Create Web Service** → Builder: **Dockerfile** → Instance: **Free** → Port: **`8000` (HTTP)** → Health check: **`/health`**.
2. Set these **Environment Variables** in Koyeb (never commit real secrets to GitHub):

| Key | Value |
|---|---|
| `BOT_TOKEN` | Token from `@BotFather` |
| `API_ID` | From `my.telegram.org` |
| `API_HASH` | From `my.telegram.org` |
| `ADMINS` | Your numeric Telegram ID(s), space-separated |
| `LOG_CHANNEL` | `-100...` |
| `CHANNELS` | `-100...` (space-separated storage channels) |
| `MULTIPLE_DB` | `True` |
| `DATABASE_URI` | MongoDB Atlas Cluster 1 URI |
| `DATABASE_URI2` | MongoDB Atlas Cluster 2 URI |
| `DATABASE_URI3` | MongoDB Atlas Cluster 3 URI |
| `DATABASE_NAME` | `Cluster0` |
| `DB_SIZE_LIMIT_MB` | `407` |
| `ULTRA_FAST_MODE` | `True` |
| `PORT` | `8000` |
| `FQDN` | `<your-app>.koyeb.app` |
| `OWNER_LNK` | `https://t.me/<your_username>` |
| `UPDATE_CHNL_LNK` | `https://t.me/<your_channel>` |
| `MAIN_CHNL_LNK` | `https://t.me/<your_main_channel>` |
| `GRP_LNK` | `https://t.me/<your_support_group>` |
| `REQST_GRP_LNK` | `https://t.me/<your_request_group>` |
| `OWNER_UPI_ID` | Your UPI ID (optional) |
| `QR_CODE` | QR image URL (optional) |

3. Deploy and verify `https://<your-app>.koyeb.app/health` returns `{"status": "ok"}`.
