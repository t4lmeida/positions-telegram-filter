# positions-telegram-filter

🇬🇧 English · 🇧🇷 [Leia em português](README.pt-BR.md)

A job-posting filter for Telegram groups. It reads the posts of a job group (text **and images**), uses Google's Gemini AI to keep only the jobs you care about, and forwards them, with the original image, to your own chat and/or to a group of yours.

It ships configured for **technology jobs** (IT, data, infrastructure, networking, support, programming, automation, telecom), but the selection criteria live in a plain text file: swap it for healthcare, administrative, internships or any other niche without touching the code.

> \*\*Language note:\*\* the default prompt, the bot's message labels ("Cargo", "Modalidade", "Local"…) and the daily summary text are in Brazilian Portuguese, because the project was built for Brazilian job groups. The criteria file can be written in any language and the model reads posts in any language, but to get English bot messages you currently need to edit the strings in `core.py` (`montar\_mensagem`) and `listener.py` (`montar\_resumo`). Contributions adding a proper language setting are welcome.

## What it does

```
Job group (source)                                                   Your chat / your group
        │                                                                     ▲
        ▼                                                                     │
 reads posts ──► merges albums ──► Gemini classifies each job ──► bot sends only the relevant ones
 (Telethon)      (multi-image)      (criteria in criterio.txt)     (image + details + link)
```

* **Retroactive scan** (`retroativo.py`): reads a period of the group (day, week, month or N days), classifies and sends. It runs once and exits.
* **Continuous listener** (`listener.py`): stays on and processes each new post as it arrives.
* **Images**: jobs posted only as an image (flyer, screenshot) are read too. Albums holding several jobs from different areas are split job by job, and the image of the matching job is the one sent.
* **Two relevance levels**: `direta` (a job in your niche) and `adjacente` (from another area but with a relevant component). Both are sent, with different labels.
* **No duplicates**: a history of already-sent jobs, shared by both modes.
* **Respects API limits**: throttles requests per minute, handles 429 errors, and stops when the daily API quota runs out, keeping progress in a cache so it can resume later.
* **Daily summary** (listener): one message per day with how many jobs arrived and how many were in your niche. Technical alerts go only to your private chat.
* **Optional monitoring**: periodic ping to an external service (such as Healthchecks.io) that alerts you if the program stops.

## Requirements

* Python 3.10 or newer
* A Telegram account that is a member of the source group
* A Telegram bot (created with @BotFather)
* A Gemini API key (the free tier is often enough for a moderate-volume group; check the current limits on your account)

## Installation

```bash
git clone https://github.com/t4lmeida/positions-telegram-filter.git
cd positions-telegram-filter
python -m venv .venv
# Windows: .venv\\Scripts\\activate    |    Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env     # Windows: copy .env.example .env
```

## Configuration

### 1\. Credentials

|What|Where to get it|Variable|
|-|-|-|
|Telegram API ID and API Hash|[https://my.telegram.org](https://my.telegram.org) → *API development tools*|`TG\_API\_ID`, `TG\_API\_HASH`|
|Bot token|In Telegram, talk to **@BotFather** → `/newbot`|`BOT\_TOKEN`|
|Your personal chat ID|Send `/start` to your bot, then use **@userinfobot** (or open `https://api.telegram.org/bot<TOKEN>/getUpdates`)|`MEU\_CHAT\_ID`|
|Gemini API key|[https://aistudio.google.com/apikey](https://aistudio.google.com/apikey)|`GEMINI\_API\_KEY`|

> The bot can only message you after you send it `/start`.

### 2\. Group IDs

Run this once (on the first run Telegram asks for your phone number and a login code):

```bash
python listar\_grupos.py
```

Copy the ID of the **source** group (where the jobs come from) into `TG\_GRUPO\_positions`.

### 3\. Destination group (optional)

If you want the bot to publish the jobs in a group for other people:

1. Create the group and add your bot as an **administrator**.
2. Under *Permissions*, turn off "Send messages" for members, so only the bot can post.
3. Run `python listar\_grupos.py` again, take the new group's ID and put it in `GRUPO\_DESTINO\_ID`.

### 4\. Gemini model

The default is `gemini-3.5-flash-lite`, but **model names and limits change over time**. If you get a 404 ("model not found") error, check which models are available to your key in Google AI Studio and set `GEMINI\_MODEL` in `.env`.

### Full variable reference

|Variable|Required|Description|
|-|-|-|
|`TG\_API\_ID`, `TG\_API\_HASH`|yes|Telegram API credentials|
|`TG\_GRUPO\_positions`|yes|Source group ID|
|`BOT\_TOKEN`|yes|Bot token|
|`MEU\_CHAT\_ID`|yes|Your personal chat (receives a copy of the jobs and all alerts)|
|`GEMINI\_API\_KEY`|yes|Gemini key|
|`GRUPO\_DESTINO\_ID`|no|Group/channel where the bot also publishes|
|`GEMINI\_MODEL`|no|Gemini model (default `gemini-3.5-flash-lite`)|
|`CRITERIO\_ARQUIVO`|no|Path to the criteria file (default `criterio.txt`)|
|`ROTULO\_DIRETA`, `ROTULO\_ADJACENTE`|no|Title line of the messages (e.g. `💻 Tech Job`)|
|`NOME\_AREA`|no|Used in the summary sentence: "…sendo X na `<NOME\_AREA>`"|
|`RODAPE`|no|Text appended to every job (good for crediting the source)|
|`RESUMO\_HORA`|no|Time of the daily summary in the listener (default `08:00`)|
|`RESUMO\_NO\_GRUPO`|no|`1` also sends the summary to the group; `0` only to you|
|`HEARTBEAT\_URL`, `HEARTBEAT\_MIN`|no|External monitor and ping interval (minutes)|
|`RPM`|no|Max Gemini calls per minute in the listener (default 12)|
|`DATA\_DIR`|no|Folder for session, history and cache (default: current folder)|
|`SESSION\_NAME`|no|Telegram session file name|

## Choosing what counts as a "relevant job"

Everything is decided by the **`criterio.txt`** file, written in natural language. It defines what is `direta`, `adjacente` and `nenhuma` (the three relevance values are fixed identifiers; the text around them is yours). The default is technology. For another niche, copy an example from the `exemplos/` folder:

```bash
cp exemplos/criterio\_saude.txt criterio.txt
```

Included examples: `criterio\_saude.txt` (healthcare), `criterio\_administrativo\_financeiro.txt` (administrative/finance) and `criterio\_estagio\_aprendiz.txt` (internships/apprenticeships). Also adjust `ROTULO\_DIRETA`, `ROTULO\_ADJACENTE` and `NOME\_AREA` in `.env`.

Tips for writing a good criteria file: list typical job titles and keywords, say what **not** to include, and tell the model whether to be "generous" or "strict" at the borderline. When you edit the criteria, the classification cache is discarded automatically.

## Usage

### Retroactive scan

```bash
python retroativo.py --periodo dia      # today since 00:00
python retroativo.py --periodo semana   # last 7 days
python retroativo.py --periodo mes      # last 30 days
python retroativo.py --dias 3           # last N days
```

Useful options:

|Option|Effect|
|-|-|
|`--dry-run`|classifies and shows the result, **sending nothing** (start here)|
|`--destino eu\|grupo\|ambos`|where to send: only you, only the group, or both (default `ambos`)|
|`--rpm N`|max calls per minute (set it to your account's limit)|
|`--paralelo N`|simultaneous Gemini calls (default 3)|
|`--ignorar-historico`|resend jobs that were already sent|
|`--sem-cache`|reclassify everything, ignoring the cache|

If the daily Gemini quota runs out midway, the program tells you and keeps what it already classified; run it again after the quota resets and it picks up where it stopped.

### Continuous listener

```bash
python listener.py
```

Keeps the program running and processes each new post. If it goes offline for a while, run `retroativo.py --periodo dia` to recover what you missed; the history prevents duplicates.

> \*\*Do not run the listener and the retroactive scan at the same time\*\* with the same session file: Telethon uses SQLite and will report `database is locked`.

## Running 24/7

The listener needs a computer that stays on. Options:

* **Your own computer.** On Windows, use *Task Scheduler* with the "At log on" trigger running `python listener.py`. You can also schedule `retroativo.py --periodo dia` to catch anything missed while the machine was off.
* **A Linux server (VPS, Raspberry Pi, cloud).** Create a `systemd` service:

```ini
\[Unit]
Description=Job listener
After=network-online.target

\[Service]
User=YOUR\_USER
WorkingDirectory=/path/to/positions-telegram-filter
ExecStart=/path/to/positions-telegram-filter/.venv/bin/python listener.py
Restart=always
RestartSec=10

\[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable --now positions
journalctl -u positions -f      # follow the log
```

Notes:

* Do the Telegram login **on the server itself** (run the program once and type the code). Don't copy the `.session` file between machines in simultaneous use.
* Don't keep the project folder inside a sync service (OneDrive, Dropbox): the session file is a SQLite database and may get corrupted.
* Free cloud offers change their rules and may stop idle machines. Read the provider's terms and keep a backup of the session and the history. Use `HEARTBEAT\_URL` to be alerted if the program stops.

## Job database

Every classified job, **from any area** (not just your niche), is saved to a SQLite database (`positions.db`, inside `DATA\_DIR`). This gives you your own dataset for queries and research: job-market snapshots by area, city, salary, contract type, and so on.

**What is stored:** job title, company, area (fixed list: technology, healthcare, sales, administrative/finance, industry/production...), sub-area, city/state, work mode, contract type, seniority, education level, monthly salary range, benefits, type of application channel, a summary, and the relevance to your criteria.

**What is NOT stored:** images, the original post text and contact details. The prompt forbids phone numbers, emails and recruiter names in the fields, and the application channel stores only its type ("email", "whatsapp", "link").

```bash
python banco.py resumo                                       # overview of the database
python banco.py exportar positions.csv                           # everything to CSV (opens in Excel)
python banco.py exportar ti.csv --area tecnologia --desde 2026-11-01
sqlite3 positions.db "SELECT cidade, count(\*) FROM positions GROUP BY 1 ORDER BY 2 DESC LIMIT 10"
```

* The **listener** and the **retroactive scan** write to the database automatically. Reclassifying a job updates its record without duplicating it.
* **Historical load:** `python retroativo.py --periodo mes --so-banco` classifies the period and writes it to the database **without sending anything** (respecting your Gemini quota).
* Each record stores the model and prompt version used, so you can tell later how it was classified.
* **Back up** `positions.db` regularly (copy the file while the service is stopped, or use the `.backup` command of `sqlite3`).

> \*\*Before sharing or publishing the database:\*\* the data comes from third parties' posts. Even without contact details, ask the source group's admin for permission before releasing the dataset, and consider your local privacy law (this is not legal advice). `banco.py exportar` already omits the posts' internal identifiers.

## Limits and costs

* The Gemini API has per-minute and per-day limits that depend on the model and on your account. They are shown in the Google AI Studio dashboard. Set `--rpm` / `RPM` below the per-minute limit.
* The program already saves calls: it drops short messages, skips repeated posts, uses the cache and stops when the daily quota runs out.
* Since the model receives several images per post, large albums cost more tokens.

## Privacy, security and responsible use

* **Never publish your `.env` or any `\*.session` file.** The session gives access to your Telegram account. The `.gitignore` already excludes them, but check before every `git push`. If something leaks, revoke the session under *Telegram → Settings → Devices*, and rotate the bot token (@BotFather) and the Gemini key.
* **The posts' content (text and images) is sent to Google's API** to be classified. Check the terms of the plan you use.
* **Ask the source group's admin for permission** before republishing their jobs elsewhere. Credit the source (use `RODAPE`; the link to the original message is already included) and send traffic back to their group instead of replacing it.
* Job posts often include phone numbers, emails and names. Don't republish candidates' personal data or private conversations.
* Follow Telegram's terms of service and the group's rules. Automating a user account carries risks: use it moderately and never spam.
* This project is not affiliated with Telegram or Google, and is provided without warranty (see the license).

## Troubleshooting

|Symptom|Likely cause and fix|
|-|-|
|`Variável X ausente` (variable X missing)|`.env` is not filled in (copy `.env.example`).|
|Gemini 404 / `NOT\_FOUND`|Model unavailable for your key. Change `GEMINI\_MODEL`.|
|429 / `RESOURCE\_EXHAUSTED`|Per-minute limit: lower `--rpm` and `--paralelo`. If it mentions a daily limit, wait for the quota to reset.|
|`database is locked`|Another process is using the same session file. Close the listener before running the scan (or vice versa).|
|Bot doesn't post to the group|The bot must be a group **administrator**, and the ID usually starts with `-100`. Check with `listar\_grupos.py`.|
|Bot doesn't message you|Send `/start` to the bot and check `MEU\_CHAT\_ID`.|
|No jobs found|Run with `--dry-run` and check the `relevancia` value in the log. The criteria may be too strict: edit `criterio.txt`.|
|Telegram login asked every time|The session file isn't being saved/read: check `DATA\_DIR` and `SESSION\_NAME`.|

## Project layout

```
core.py              configuration, Gemini classification, history, cache and sending
retroativo.py        scan of a time period
listener.py          continuous processing, daily summary and monitoring
banco.py             SQLite database with all jobs (overview and CSV export)
listar\_grupos.py     lists your groups with their IDs
limpar\_destino.py    deletes ALL messages of the destination group (asks for confirmation)
criterio.txt         selection criteria (default: technology)
exemplos/            ready-made criteria for other niches
.env.example         configuration template
```

Files generated at runtime (ignored by Git): `positions\_enviadas.json`, `cache\_classificacao.json`, `estatisticas\_diarias.json`, `positions.db` and `\*.session`.

## Contributing

Contributions are welcome: new criteria examples, documentation improvements, fixes and ideas (a language setting for bot messages is a good first issue). Open an *issue* describing the problem or suggestion, or send a *pull request*. When sharing logs, **remove tokens, keys and private IDs**.

## License

[MIT](LICENSE).

