# Posting Alert Bot

This bot checks bank and private equity job sites for new **internships in Fall 2027, Spring 2028 and Summer 2028**. When it finds one, it sends a push notification to your phone with the firm, the role and a link to apply.

It runs on GitHub's servers, so your laptop can be off.

## How it works
1. GitHub Actions runs `check_postings.py` on a schedule. It asks for every 15 minutes, but GitHub often runs it hours apart (see Timing).
2. The script asks each firm's job system for postings that match your filters in `firms.json`.
3. It compares the results to `seen.json`, the full list of everything it has already seen.
   Anything posted since the last check gets caught on the next one, so nothing is missed.
4. For each new posting, it sends a phone alert through **ntfy**. Then it updates `postings.md` (everything currently open) and `new_postings_log.md` (a history of every alert).

## Firms watched now
| Firm | Job system |
|---|---|
| Piper Sandler, Wells Fargo, Morgan Stanley, Guggenheim, Huntington (incl. Capstone Partners), Ares, Bain Capital | Workday |
| William Blair, Lincoln International | Greenhouse |

**Not supported yet:** JPMorgan, Goldman Sachs, Citi, Moelis, Evercore, KKR, Stout, Fifth Third, KeyBanc, Baird, BofA, BGL.
Their sites use different systems. Turn on each bank's own email job alerts for these.

---

## Setup (about 15 minutes)

### 1. Phone alerts (ntfy)
1. Install the free **ntfy** app (iPhone App Store or Google Play).
2. Tap **+** and subscribe to a topic. Pick a long, random name nobody could guess, like `ethan-ib-alerts-7k3q9x`.
   Anyone who knows the name can see your alerts, so keep it private.
3. Allow notifications when your phone asks.

### 2. Create the GitHub repository
1. Go to github.com and create a **new repository**, for example `posting-alert-bot`.
   - **Public** repo: GitHub Actions is free and unlimited. Nothing in this project is private, and your ntfy topic stays hidden as a secret.
   - **Private** repo: free accounts get 2,000 Actions minutes a month. That isn't enough for every 15 minutes, so change the schedule in `.github/workflows/check.yml` to `*/30 * * * *`.
2. Upload every file in this folder, **including the `.github` folder**. Files and folders that start with a dot are hidden in Finder; press **Cmd + Shift + .** to show them.
   Or ask Claude to push it for you once Git is set up with your GitHub login.

### 3. Add your ntfy topic as a secret
Repository → **Settings → Secrets and variables → Actions → New repository secret**
- Name: `NTFY_TOPIC`
- Value: your topic name from step 1

### 4. Allow the bot to save its memory
Repository → **Settings → Actions → General → Workflow permissions** → choose **Read and write permissions** → Save.

### 5. Test it
Repository → **Actions** tab → **Check job postings** → **Run workflow**.
Within a minute or two your phone should get **"✅ Posting Alert Bot is live"**, plus a count of the postings already open.
After that, you'll only hear from it when something new appears.

---

## Changing what it watches
Edit `firms.json`:
- **`internship`**: words that mark a title as an internship.
- **`terms`**: the seasons you want. A title with no date is skipped.
- **`exclude_always`** and **`exclude_topics`**: words that knock a title out, such as "senior" or "software." Deal-team titles skip the topic list.
- **`exclude_locations`**: locations to skip, such as overseas offices.
- **`"enabled": false`** pauses one firm.

To add a Workday firm, open its careers page. A URL like `https://NAME.wd5.myworkdayjobs.com/SITE` gives you `base`, `tenant` (NAME) and `site` (SITE).

## Good to know
- **Timing:** GitHub delays scheduled jobs. In December 2026 the runs were about 4 to 8 hours apart, so an alert can come hours after a posting goes up. Nothing is skipped.
- **Auto-pause:** GitHub pauses schedules in public repos after 60 days with no activity. If alerts stop, go to the Actions tab and re-enable the workflow.
- **Firm warnings:** if one firm's site changes and the bot can't read it for about 2 hours, you'll get a ⚠️ alert naming that firm.
- **Grad year:** many "2028 Summer" programs are for students graduating Dec 2028 – June 2029. Check the grad-year line on each posting.
- **Pacing:** the bot only reads public job listings, waits between requests, and backs off if a site asks it to slow down.

## Run it on your Mac
```bash
DRY_RUN=1 python3 check_postings.py
```
This checks everything and prints the results without sending alerts or saving anything.
