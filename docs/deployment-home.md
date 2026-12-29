# Running on your own PC with Tailscale Funnel

Everything runs in Docker on your PC. Tailscale Funnel gives it a public HTTPS address. No domain,
server or router change is needed. The site works only while the PC is on, awake and online.

```
Visitor -> https://<pc>.<tailnet>.ts.net -> Tailscale on Windows -> localhost:8080 -> web, API, database, AI
```

## 1. Set up Tailscale (Windows)

1. Download from https://tailscale.com/download, install it and sign in. Choose the free Personal plan.
2. At https://login.tailscale.com/admin/machines you can rename your PC, for example `helpdesk`.
3. At https://login.tailscale.com/admin/dns turn on **MagicDNS** and **HTTPS Certificates**.
4. Your address is the machine name plus the tailnet name shown on that page, for example
   `helpdesk.tail1234.ts.net`.

Certificate names are listed in public logs, so do not put personal details in the machine name.

## 2. Configure the app (Ubuntu in WSL)

```bash
cd ~/ai-helpdesk
git checkout main && git pull
cp .env.production.example .env.production
chmod 600 .env.production
sed -i "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$(openssl rand -hex 32)/" .env.production
sed -i "s/^JWT_SECRET=.*/JWT_SECRET=$(openssl rand -hex 32)/" .env.production
nano .env.production    # set SITE_ADDRESS=helpdesk.tail1234.ts.net (no https://)
```

Set `SITE_ADDRESS` to your own address. Never commit `.env.production`.

## 3. Start the app (Ubuntu in WSL)

Start Docker Desktop first.

```bash
echo "alias dc='docker compose -f docker-compose.prod.yml -f docker-compose.funnel.yml --env-file .env.production'" >> ~/.bashrc
source ~/.bashrc

dc up -d --build                 # the first build takes several minutes
dc exec ollama ollama pull qwen2.5:3b
dc exec ollama ollama pull nomic-embed-text
dc exec api alembic upgrade head
dc exec api python -m scripts.seed_taxonomy
dc exec api python -m scripts.seed_holidays
dc exec api python -m scripts.import_articles
dc exec api python -m scripts.create_admin you@example.com "Your Name"
dc ps                            # every service should be "running"
```

Open http://localhost:8080 on your PC. You should see the sign-in page.

This stack has its own database, separate from your development one, so it starts empty.
**Do not run `scripts.seed`.** Its accounts use a password published in the README. For sample
tickets use `scripts.seed_demo_data`; `--clear` removes them.

## 4. Publish it (Windows PowerShell)

```powershell
tailscale funnel --bg 8080
tailscale funnel status
```

The first time, follow the link it prints to allow Funnel. A new address can take about 10 minutes
to work. Test it from your phone on mobile data, not your home Wi-Fi.

To take the site offline:

```powershell
tailscale funnel reset
```

## 5. Keep it running

- Windows **Settings > System > Power**: set sleep when plugged in to **Never** while you need the site.
- Docker Desktop **Settings > General**: turn on **Start Docker Desktop when you sign in**.
- After a restart, sign in to Windows. The containers and Funnel start again by themselves.

## Back up (Ubuntu in WSL)

```bash
cd ~/ai-helpdesk
./deploy/backup.sh
cp -r ~/backups /mnt/c/Users/<your-windows-name>/Documents/helpdesk-backups
```

To restore a database backup, follow the restore commands in [deployment.md](deployment.md).

## Updating after a change

```bash
cd ~/ai-helpdesk
git pull
dc up -d --build
dc exec api alembic upgrade head
```

## Security

- Anyone who has the address can reach the sign-in page, so use long, unique passwords.
- Keep `ALLOW_REGISTRATION=false`.
- Only the web server is published. The database and Ollama are not.
- Use demo data or your own test mailboxes, never other people's real email.
- Run `tailscale funnel reset` when you are not showing the project.
- Keep Windows, Docker Desktop and Tailscale up to date.
