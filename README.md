<p align="center">
  <img src="static/icon-192.png" width="96" alt="Gigonomics icon">
</p>

<h1 align="center">Gigonomics</h1>

<p align="center">
  <b>A self-hosted earnings and tax-deduction tracker for gig drivers.</b><br>
  Log your blocks (or upload a screenshot and let it read them), see what you really make per hour after gas,
  and keep your mileage, supplies and phone-bill deductions ready for tax time.
</p>

<p align="center">
  Amazon Flex · Walmart Spark · Veho · DoorDash · Uber Eats · Uber · Lyft · Instacart · Grubhub · Shipt · Roadie · Gopuff
</p>

![Dashboard](docs/images/dashboard.png)

> Gigonomics isn't affiliated with any of the companies above. It isn't tax advice either: it does the
> arithmetic and keeps the records, and a tax professional can tell you what applies to you.

## Contents

- [What it does](#what-it-does)
- [Tour](#tour)
  - [Dashboard](#dashboard)
  - [Logging a block](#logging-a-block)
  - [Deductions](#deductions)
  - [Settings](#settings)
  - [Accounts and people](#accounts-and-people)
  - [On your phone](#on-your-phone)
- [Every option](#every-option)
- [Install](#install)
  - [Try it on a Windows PC](#try-it-on-a-windows-pc)
  - [Run it on Unraid](#run-it-on-unraid)
  - [Automatic Docker image](#automatic-docker-image-github-actions)
  - [Unraid template](#unraid-template-docker-tab-no-compose)
  - [Environment variables](#environment-variables)
- [Security and privacy](#security-and-privacy)
- [Locked out?](#locked-out)
- [Project layout](#project-layout)

## What it does

| Feature | |
|---|---|
| **Dashboard** | Yearly gross and net, net per hour for each gig app, miles and the mileage deduction, progress toward a weekly goal, and a stacked chart of the last 14 days. |
| **Blocks** | Start a timer when you begin and End when you finish, log each block by hand, or upload a screenshot of your earnings screen and it fills in the date, app, pay, tips and times with OCR. Optional odometer readings work out the miles. |
| **Deductions** | Mileage is filled in from your blocks automatically. Add supplies (with receipt photos), tolls, parking and your phone bill, all in one filterable table with totals. |
| **Exports** | One Excel workbook with live formulas, or a CSV of every deduction or every block. |
| **Multi-user** | Invite friends with a one-time link. Each person only ever sees their own data. |
| **Works on a phone** | Add it to your home screen and it opens full screen like an app. Light, dark or match-device theme. |
| **Self-hosted** | One small Python app and a SQLite file. It runs on a PC for testing and in Docker on Unraid. |

## Tour

### Dashboard

The home page shows the selected year at a glance:

- **Yearly gross and net.** Net is gross pay minus an estimated gas cost: miles ÷ MPG × gas price.
- **Net per hour** for each gig app you've turned on.
- **Miles logged** and what they're worth at the IRS rate.
- **This week** against your weekly goal.
- **By day, last 14 days:** a stacked bar per day in each app's brand colour. Switch between Net and Gross, and hover or tap a bar for the breakdown. The dashed line is the daily pace you need to hit your goal (weekly goal ÷ work days).
- **Recent blocks**, with net per hour for each one.

Dark mode on a computer, and the same dashboard on a phone:

<p>
  <img src="docs/images/dashboard-dark.png" width="560" align="top" alt="Dashboard on a computer">
  <img src="docs/images/phone-dashboard.png" width="240" align="top" alt="Dashboard on a phone">
</p>

On a phone, tap a bar for that day's breakdown:

<p align="center"><img src="docs/images/phone-chart.png" width="240" alt="Chart tooltip on a phone"></p>

### Logging a block

**Time it as you go** (turn on **Block timer** in Settings first; it's off by default): pick the app on the dashboard, enter your starting odometer if you like (tap the box to fill in
your last reading), and tap **Start block**. The timer keeps running even if your phone locks or you close the app.
When you're done, enter the ending odometer and tap **End block**: the Log block form opens with the date, app, times,
hours and miles filled in, so you only add the pay (or upload the earnings screenshot) and save. If you leave before
saving, the dashboard keeps a "Finish logging" reminder until you save or discard it.

<p align="center"><img src="docs/images/phone-timer.png" width="240" alt="A block timer running on a phone"></p>

**Or log it afterwards:** Tap **+ Log a block**. Drop in a screenshot of your earnings or trip summary, or paste one on a computer.
The app reads it and fills in what it finds, marked in green. Check it, add anything missing, and save.

<p>
  <img src="docs/images/log-block.png" width="560" align="top" alt="Logging a block from a screenshot on a computer">
  <img src="docs/images/phone-log-block.png" width="240" align="top" alt="Logging a block from a screenshot on a phone">
</p>

- **What it reads:** date, which app, pay (it prefers a labelled total, then base + tips), tips, start and end time, duration and miles. Light and dark-mode screenshots both work.
- **Odometer (optional):** enter start and end readings and the miles fill in. Tap an empty start box to fill in your last end reading.
- **Live preview:** gas estimate, net, and net per hour update as you type.
- **The screenshot is kept** with the block, so you can open it later.
- **Typing it in works too.** Screenshot reading is optional, and nothing needs it.

Every block is listed in a spreadsheet-style table. Click any cell to edit it.

<p>
  <img src="docs/images/blocks-table.png" width="560" align="top" alt="Blocks table on a computer">
  <img src="docs/images/phone-blocks-table.png" width="240" align="top" alt="Blocks table on a phone">
</p>

### Deductions

One page for the year's deductions, with totals at the top and Export CSV / Export Excel buttons.

<p>
  <img src="docs/images/deductions.png" width="560" align="top" alt="Deductions page on a computer">
  <img src="docs/images/phone-deductions.png" width="240" align="top" alt="Deductions page on a phone">
</p>

- **Mileage** is filled in from your blocks at the IRS standard rate. **+ Add other miles** covers business driving that wasn't part of a block, like getting sent home from the station or a trip just to buy supplies.
- **Supplies & expenses:** flashlights, bins, a hand truck, a phone mount, plus tolls and parking. Set a business-use % for anything you also use personally, and attach a receipt photo now or later.
- **Phone bill:** enter it once and tick "Same bill for every month through December". The **business-use % calculator** works the percentage out from your block hours and your phone's Screen Time, then fills in the form and a note explaining how you got it.

<p>
  <img src="docs/images/phone-bill.png" width="560" align="top" alt="Phone bill calculator on a computer">
  <img src="docs/images/phone-phone-bill.png" width="240" align="top" alt="Phone bill calculator on a phone">
</p>

**All entries** puts every trip, purchase and bill in one table in date order, with a running total.
Filter it to one type and the numbering, running total and TOTAL row follow the filter.

<p>
  <img src="docs/images/all-entries.png" width="560" align="top" alt="All entries table on a computer">
  <img src="docs/images/phone-all-entries.png" width="240" align="top" alt="All entries table on a phone">
</p>

![All entries filtered to supplies](docs/images/all-entries-filtered.png)

Block miles are read-only here (change them on the Blocks page), so a block and its mileage can't get out of step.

### Settings

<p>
  <img src="docs/images/settings.png" width="560" align="top" alt="Settings on a computer">
  <img src="docs/images/phone-settings.png" width="240" align="top" alt="Settings on a phone">
</p>

Everything here is per person except the admin sections. Each section folds away: tap its heading to open or close it,
and a closed section shows a one-line summary of its current setting. The app remembers which ones you keep open.

- **Appearance:** Light, Dark, or Match device. It's saved to your account, so it follows you to every device.
- **Gig apps:** tick the apps you drive for. Only those appear in the platform dropdown and get a net/hr tile. Blocks you've already logged keep their app even if you untick it.
- **Earnings → Gas & net pay:** your car's MPG and the gas price. Changing them recalculates every block.
- **Earnings → Weekly goal:** weekly goal and work days per week. These drive the progress bar and the dashed daily-pace line. Set the goal to 0 to hide them.
- **Dashboard year:** "Current year" rolls over on January 1, or pin a year to look back at it.
- **Block timer:** shows Start / End block buttons on the dashboard. Off by default to keep the dashboard simple.

![Your account](docs/images/account.png)

- **Your account:** change your username, email or password. A new password signs out your other devices. You can also delete your account and all your data here.

### Accounts and people

<p>
  <img src="docs/images/people.png" width="560" align="top" alt="People admin on a computer">
  <img src="docs/images/phone-people.png" width="240" align="top" alt="People admin on a phone">
</p>

The first person to set it up is the **admin**, so create your account before putting the app on a domain
(see [Run it on Unraid](#run-it-on-unraid), step 6). Admins can:

- **Invite people** with a one-time link that expires after 7 days. The person picks their own username and password.
- **Manage accounts:** set a temporary password (they must choose a new one and are told you reset it), email them a reset code, make or remove admins, or delete an account and its data.
- **There's no screen that shows anyone else's blocks, miles or bills**, admin included.

![Email and IRS rates (admin)](docs/images/email-and-rates.png)

- **Email for password resets:** add SMTP settings (for Gmail, an app password) and "Forgot password?" emails a 6-digit code. Without email, people ask the admin for a temporary password.
- **IRS standard mileage rates:** 2024 to 2026 come preloaded. Add each new year when the IRS announces it (usually in December), in dollars (0.725) or cents (72.5).

<p>
  <img src="docs/images/sign-in.png" width="360" align="top" alt="Sign-in page on a computer">
  <img src="docs/images/phone-sign-in.png" width="240" align="top" alt="Sign-in page on a phone">
</p>

### On your phone

![Gigonomics on a phone](docs/images/mobile.png)

- **iPhone:** open it in **Safari** → Share → **Add to Home Screen**.
- **Android:** open it in Chrome → ⋮ → **Add to Home screen** or **Install app**.

It opens full screen with its own icon. Add it from the address you'll always use (for example your subdomain).
On iPhone the home-screen app keeps its own sign-in, separate from Safari.

## Every option

### Per person (Settings)

| Option | Default | What it does |
|---|---|---|
| Theme | Match device | Light, Dark, or follow the phone or computer's setting |
| Gig apps | Amazon Flex, Walmart Spark | Which apps show in the dropdown, dashboard tiles and chart |
| MPG | 25 | Used for the gas estimate: miles ÷ MPG × gas price |
| Gas price | $3.00 / gal | Same |
| Weekly goal | $400 | Progress bar and daily-pace line. 0 hides them |
| Work days per week | 3 | Daily pace = weekly goal ÷ work days |
| Dashboard year | Current year | Which Jan–Dec the dashboard totals cover |
| Block timer | Off | Start / End block buttons on the dashboard |
| Phone business % and provider | 50%, blank | Pre-filled from the last bill you entered |

### Server-wide (admins)

| Option | What it does |
|---|---|
| Invites | One-time join links, valid for 7 days |
| Accounts | Temporary password, email a reset code, make or remove admin, delete |
| Email (SMTP) | Server, port, STARTTLS / SSL / none, username, password, from address, plus a test button |
| IRS rates | Business, medical, moving and charity rates per year. Trips use their own year's rate |

### Supported gig apps

| App | Chart colour | | App | Chart colour |
|---|---|---|---|---|
| Amazon Flex | blue | | Instacart | orange |
| Walmart Spark | yellow | | Veho | orange |
| DoorDash | red | | Grubhub | orange |
| Uber Eats | green | | Shipt | green |
| Uber (rides) | black (light grey in dark mode) | | Gopuff | light blue |
| Lyft | pink | | Roadie, Other gig work | grey |

Screenshot reading recognises all of them. A few brands share a colour family, so hover or tap a bar to tell them apart.

### Expense categories

Supplies & equipment · Tolls · Parking · Other

### Exports

| Button | Where | What you get |
|---|---|---|
| Export Excel | Deductions, Blocks | `gigonomics_YEAR.xlsx`: opens on **All deductions** (every trip, purchase and bill with a total), then Summary, Mileage, Blocks, Phone and Expenses sheets, with live formulas |
| Export CSV | Deductions | `deductions_YEAR.csv`: every trip, purchase and bill, with a total |
| Export CSV | Blocks | `blocks_YEAR.csv`: every block with gas, net and net/hr |

## Install

Needs Python 3.10+ for the PC version, or Docker. Screenshot reading uses the free **Tesseract OCR**.
Without it everything else works, and screenshots are saved but not read.

### Try it on a Windows PC

```powershell
cd gigonomics
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Open http://localhost:8080 and create your admin account. Data is saved in `data\`
(`mileage.db` plus an `uploads` folder).

For screenshot reading, install Tesseract from https://github.com/UB-Mannheim/tesseract/wiki with the defaults
and restart. The app finds it by itself, and an admin can check it at the bottom of Settings.
(On macOS or Linux, activate with `source .venv/bin/activate`.)

### Run it on Unraid

The included `docker-compose.yml` runs the app straight from the project folder on the official
`python:3.12-slim` image, so nothing needs building. It needs the **Compose Manager** plugin.

1. Copy the project files to `/mnt/user/appdata/gigonomics`, so that `app.py`, `ocr.py`, `requirements.txt`, `templates` and `static` sit directly inside it.
2. **Docker → Compose → Add New Stack**, and name it `gigonomics`.
3. Open the gear icon → **Edit Stack → Compose File** and paste in `docker-compose.yml`. Then:
   - change `SECRET_KEY` to any random text,
   - replace `YOUR-SERVER-IP` in the icon line with your server's IP,
   - if port 8095 is taken, change it in `ports` and in the icon line (leave `[PORT:8080]` alone).
4. Click **Compose Up**. The first start takes about a minute while it installs Tesseract and the Python packages. It's ready when the log says `Serving on http://0.0.0.0:8080`.
5. Docker tab → click the container's icon → **WebUI**.
6. **Create your admin account right away, from your home network**, before you connect a domain, tunnel or
   reverse proxy. Whoever finishes setup first becomes the admin, so claim it while only your network can reach it.
   Then set up outside access.

**Updating:** copy the new files over the old ones (don't delete the folder, because `data` lives inside it),
then Compose Down and Compose Up.

**Backups:** back up `/mnt/user/appdata/gigonomics/data`. `mileage.db` holds everyone's data and `uploads/` holds the screenshots and receipts.

**From outside your home:** use an HTTPS reverse proxy, a Cloudflare Tunnel or a VPN rather than a raw port forward,
and only after you've created your admin account (step 6). As a safety net, if a brand-new install with no accounts
is opened from outside your network, the setup page asks for the code in `data/setup-code.txt` (a file only someone
with access to your server can read), so a stranger who finds the address first still can't claim the admin account.

A `Dockerfile` is included too. GitHub can build a ready-made image from it automatically, which starts in seconds and
doesn't need internet at start (see below).

### Automatic Docker image (GitHub Actions)

`.github/workflows/docker.yml` builds the image, starts it to check it works, and pushes it to Docker Hub.
It runs whenever you push a change to the app's code (not for README-only changes), when you tag a version,
or when you press **Run workflow** on the Actions tab.

**One-time setup**

1. On Docker Hub: **Account settings → Personal access tokens → Generate new token**, with **Read & Write** access. Copy it.
2. On GitHub, in your repository: **Settings → Secrets and variables → Actions**.
   - **Variables** tab → New repository variable: name `DOCKERHUB_USERNAME`, value your Docker Hub username.
   - **Secrets** tab → New repository secret: name `DOCKERHUB_TOKEN`, value the token from step 1.
3. Push to `main`. The run appears on the **Actions** tab, and when it's green the image is at
   `docker.io/YOURNAME/gigonomics`. The repository is created on Docker Hub automatically the first time.

**Tags it publishes**

| When | Tags |
|---|---|
| Push to `main` | `latest`, and `sha-abc1234` (that exact commit) |
| You tag a version, e.g. `git tag v1.2.0 && git push origin v1.2.0` | `1.2.0` and `1.2` |
| Pull request | builds and tests only, nothing is published |

**Using the published image on Unraid**

Change your stack's compose file to this, with your details filled in. Your data stays where it is, because the
`data` folder is mounted at the same place:

```yaml
services:
  gigonomics:
    image: YOURNAME/gigonomics:latest
    container_name: gigonomics
    ports:
      - "8095:8080"
    environment:
      - SECRET_KEY=change-this-to-something-random
      - TZ=America/Chicago
    volumes:
      - /mnt/user/appdata/gigonomics/data:/data
    labels:
      net.unraid.docker.webui: "http://[IP]:[PORT:8080]/"
      net.unraid.docker.icon: "https://raw.githubusercontent.com/YOURNAME/gigonomics/main/static/icon.png"
    restart: unless-stopped
```

Keep the same `SECRET_KEY` you use now so nobody gets signed out. To update after a new build, use
**Update Stack** in Compose Manager (it pulls the new image and restarts). With the image, the app's code
no longer needs to be copied to the server; only the `data` folder lives there.

### Unraid template (Docker tab, no Compose)

`templates/gigonomics.xml` is a ready-made Unraid template. It gives the container its icon, WebUI link,
Project and Support links and screenshots in the Docker tab, the same way apps from the Apps store look.
It needs the image on Docker Hub first (see above).

1. Replace `DOCKERHUB_USER` and `GITHUB_USER` in `templates/gigonomics.xml` and `ca_profile.xml` with your names, and push.
2. On the server, save the template where Unraid looks for your own templates:

   ```bash
   curl -fsSL -o /boot/config/plugins/dockerMan/templates-user/my-Gigonomics.xml \
     https://raw.githubusercontent.com/GITHUB_USER/gigonomics/main/templates/gigonomics.xml
   ```

3. **Docker → Add Container**, pick **Gigonomics** under User templates, check the fields, and click **Apply**.

**Switching from the Compose stack:** Compose Down the old stack first (both use the name `gigonomics` and the same port).
In the template, set **Data** to `/mnt/user/appdata/gigonomics/data` so it uses your existing database, and under
**Show more settings** put the same `SECRET_KEY` you had in the compose file. Leave it blank and everyone simply signs in again.
Unraid passes your server's time zone to the container automatically.

**Submitting to Community Applications:** the repository also has what the store asks for: `ca_profile.xml`,
a `LICENSE`, and the template under `templates/`. Submit the GitHub repository at https://ca.unraid.net/submit/new,
run Validate and Scan, then send it for review.

### Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `DATA_DIR` | `./data` | Where the database and uploads live |
| `PORT` | `8080` | Web port |
| `SECRET_KEY` | random, saved in `data/.secret_key` | Signs the sign-in cookie |
| `TESSERACT_CMD` | auto-detected | Path to Tesseract if it isn't found |
| `FLASK_DEBUG` | off | `1` for auto-reload while testing on a PC |

## Security and privacy

- Every record belongs to one person, and every query, upload and export is limited to whoever is signed in.
- Passwords are stored as salted hashes. Reset codes expire after 15 minutes and allow 5 tries.
- Five wrong passwords from one address (or 20 from anywhere) pause sign-in for 5 minutes.
- Changing a password signs out that person's other devices. "Keep me signed in" lasts 30 days.
- Sign-in cookies are marked secure whenever the app is reached over HTTPS.
- Form submissions from other websites (including your other subdomains) are refused, and the app can't be shown inside another site's frame.
- Sign-in and "forgot password" take the same time whether or not an account exists, so they can't be used to find usernames.
- Anything you type that starts like a spreadsheet formula (`=`, `+`, `-`, `@`) is kept as plain text in Excel and CSV exports.
- Deleting a block deletes its screenshot, and screenshots that were read but never saved are cleared after a day.
- The data sits on your server, so whoever runs the server could open the database file directly. The app itself never shows anyone another person's data.

## Locked out?

On the server (Unraid terminal):

```bash
docker exec gigonomics python app.py list-users
docker exec gigonomics python app.py reset-password YOURNAME   # prints a temporary password
```

## Project layout

```
gigonomics/
├── app.py               the web app (Flask + SQLite)
├── ocr.py               screenshot reading (Tesseract)
├── requirements.txt     flask, openpyxl, waitress, pytesseract, Pillow
├── docker-compose.yml   Unraid / Compose Manager stack
├── Dockerfile           the ready-made image
├── .github/workflows/   builds and publishes the image to Docker Hub
├── templates/           pages, plus gigonomics.xml (the Unraid template)
├── ca_profile.xml       Community Applications profile
├── LICENSE              MIT
├── static/              icons and web-app manifest
└── docs/images/         screenshots for this page (computer and phone)
```
