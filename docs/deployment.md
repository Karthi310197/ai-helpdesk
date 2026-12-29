# Deploying to Oracle Cloud

One Always Free ARM server runs everything. Caddy serves the React app over HTTPS and passes
`/api` to FastAPI. The database and the AI models are not reachable from the internet.

Each step says where to run it: **Oracle console** (website), **your PC** (Ubuntu in WSL) or
**the server** (after SSH).

## 1. Create the server (Oracle console)

1. Sign up at https://www.oracle.com/cloud/free/. A credit card is needed to verify you.
   Pick the home region nearest you. It cannot be changed later.
2. Open **Compute > Instances > Create instance** and set:
   - Name: `helpdesk`
   - Image: **Canonical Ubuntu 24.04**
   - Shape: **Ampere > VM.Standard.A1.Flex**, **2 OCPUs**, **12 GB** memory
   - Networking: create a new virtual cloud network and public subnet, and assign a public IPv4 address
   - SSH keys: **Generate a key pair**, then **download the private key**. You cannot get it again.
   - Boot volume: custom size **100 GB**
3. Check that the choices are marked **Always Free eligible**, then select **Create**.
4. Copy the **public IP address** when the instance is running.

"Out of host capacity" means no free ARM server is available right now. Try again later.

## 2. Open the web ports (Oracle console)

**Networking > Virtual cloud networks > your network > your public subnet > Default Security List >
Add Ingress Rules.** Add two rules, leaving **Stateless** unticked:

| Source CIDR | Protocol | Destination port |
|---|---|---|
| `0.0.0.0/0` | TCP | 80 |
| `0.0.0.0/0` | TCP | 443 |

Do not open any other port. SSH (22) is already open.

## 3. Get a host name

1. Sign in at https://www.duckdns.org.
2. Add a subdomain, for example `yourname`.
3. Put the server's public IP in **current ip** and select **update ip**.

Your address is now `yourname.duckdns.org`. A domain you own works too: add an `A` record that
points to the server's IP.

## 4. Connect to the server (your PC)

```bash
mkdir -p ~/.ssh
cp /mnt/c/Users/<your-windows-name>/Downloads/<your-key-file>.key ~/.ssh/oracle.key
chmod 600 ~/.ssh/oracle.key
ssh -i ~/.ssh/oracle.key ubuntu@<server-ip>
```

## 5. Install Docker (the server)

These follow https://docs.docker.com/engine/install/ubuntu/.

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y ca-certificates curl git
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | sudo tee /etc/apt/sources.list.d/docker.list
sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker ubuntu
exit
```

Connect again with the `ssh` command from step 4, so the group change applies.

## 6. Get the code and set the secrets (the server)

```bash
git clone https://github.com/Karthi310197/ai-helpdesk.git
cd ai-helpdesk
cp .env.production.example .env.production
chmod 600 .env.production
sed -i "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$(openssl rand -hex 32)/" .env.production
sed -i "s/^JWT_SECRET=.*/JWT_SECRET=$(openssl rand -hex 32)/" .env.production
nano .env.production    # set SITE_ADDRESS=yourname.duckdns.org
```

Never commit or share `.env.production`.

## 7. Start the app (the server)

```bash
echo "alias dc='docker compose -f docker-compose.prod.yml --env-file .env.production'" >> ~/.bashrc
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

**Do not run `scripts.seed` here.** It creates accounts with a password that is published in the
README. If you want sample tickets for the dashboard, `scripts.seed_demo_data` is safe: its users
cannot sign in, and `--clear` removes them.

## 8. Test it

Open `https://yourname.duckdns.org` and check that:

- the padlock shows and you can sign in as your admin
- **Users** lets you create one agent and one user
- **Get help** answers "My laptop will not turn on" (the first answer is slow)
- a new ticket gets an AI summary after a short wait

## 9. Back up (the server)

```bash
./deploy/backup.sh
(crontab -l 2>/dev/null; echo "0 2 * * * $HOME/ai-helpdesk/deploy/backup.sh >> $HOME/backup.log 2>&1") | crontab -
```

This backs up every night at 02:00 server time (UTC). Those files are still on the server, so copy
them to your PC now and then. Run this **on your PC**:

```bash
scp -i ~/.ssh/oracle.key -r ubuntu@<server-ip>:backups ~/helpdesk-backups
```

To restore a database backup (this **replaces** the current data):

```bash
dc stop api worker
dc exec db dropdb -U helpdesk helpdesk
dc exec db createdb -U helpdesk helpdesk
gunzip -c ~/backups/db-<date>.sql.gz | dc exec -T db psql -U helpdesk helpdesk
dc start api worker
```

## Updating after a change

```bash
cd ~/ai-helpdesk
git pull
dc up -d --build
dc exec api alembic upgrade head
```

## If something goes wrong

| Symptom | Check |
|---|---|
| The page does not load at all | The two ingress rules in step 2, and that DuckDNS shows the right IP |
| Still not loading, rules are right | Open the ports on the server too: `sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT`, the same for `443`, then `sudo netfilter-persistent save` |
| Certificate warning | `dc logs web`. Caddy needs port 80 open and the host name pointing at the server |
| "502" after signing in | `dc logs api`. It refuses to start if a secret is missing or weak |
| No AI summary or slow answers | `dc logs api` and `dc exec ollama ollama list` |

## What is not set up yet

- **Email notifications** are off. They will use Microsoft 365 later.
- **Monitoring:** nothing alerts you if the server stops.
- Oracle can reclaim an idle free server, so keep your backups.
