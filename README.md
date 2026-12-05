# Form D Raise Tracker

Every day this reads the SEC's list of new Form D filings, drops the funds, SPVs and real estate deals, and keeps operating companies that just raised money. For each one it tries to find the website, a one-line description, and open roles, then publishes a dashboard on GitHub Pages.

It runs on GitHub's free scheduled jobs, so your laptop can be off.

## Setup (about 10 minutes)

1. **Create a repo.** On GitHub, make a new repository (private is fine for the code, see the Pages note below) and upload everything in this folder, including the hidden `.github` folder.

2. **Add your SEC contact.** The SEC requires automated tools to identify themselves. In the repo go to Settings → Secrets and variables → Actions → New repository secret.
   - Name: `SEC_USER_AGENT`
   - Value: your name and email, for example `Edison An you@example.com`

3. **Turn on the dashboard.** Settings → Pages → Build and deployment → Source: "Deploy from a branch", Branch: `main`, folder: `/docs`. Save. The page address appears there after a minute.
   On a free GitHub account, Pages only works from a public repo, and a Pages site is public on the internet either way (a paid plan lets the code repo be private, but the site still isn't). Everything on the dashboard comes from public SEC filings and company websites, so a public repo is usually fine. If you'd rather keep it private, skip Pages: make the repo private, and view the dashboard locally after a `git pull` by running `python -m http.server -d docs` and visiting http://localhost:8000. Scheduled jobs on private repos draw from the free plan's monthly Actions minutes; the daily run uses a few minutes and the backfill up to a few hours, which fits.

4. **Run the first backfill.** Actions tab → "Daily Form D pull" → Run workflow → set days to `90` → Run. The first run reads about three months of filings and checks thousands of websites, so expect 1 to 3 hours. After that, the daily run takes a few minutes.

From then on it runs every morning at 6:17 am Central.

## What's on the dashboard

- **Filters:** date range, search, and toggles for Healthtech, NYC, Venture-size ($2M to $150M), Founded within 5 years, Has open roles, and Role keyword match.
- **Role keywords:** job titles containing these words get highlighted (default: growth, partnership, operations, community, business development, chief of staff, strategy, go-to-market, founding). Edit the box on the page, or change the default in `tracker/config.py`.
- **Each company:** amount raised so far and the target, number of investors, executives and directors named on the filing, website and blurb, open roles, and links to the SEC filing, a Google search and a LinkedIn search.

## What it can't tell you

- **Form D has no investor names and no round name.** "$12.5M from 9 investors" is what you get.
- **Not every raise files a Form D.** Some companies file late or never, some use exemptions that don't need one, and crowdfunding uses Form C. Big rounds announced in the press sometimes have no Form D.
- **Websites are guessed** from the company name (acmehealth.com, acmehealth.ai, getacmehealth.com…) and kept only when the page title matches. Expect misses, and occasionally a wrong match. The Google and LinkedIn links are there for those.
- **Open roles** come only from public Greenhouse, Lever and Ashby boards. Companies hiring through Workable, Rippling, LinkedIn or their own page show "No public board found" even if they're hiring. A board marked "matched by name, verify" was found by guessing the board name, not from a link on the company's site.
- **Healthtech tagging** uses the filing's industry group plus keywords in the name and blurb, so it will include some clinics and physician practices, and miss healthtech companies that file as "Other Technology" without a health word in their name or site.
- **Fund filtering** uses the industry group, fund exemptions, and name patterns ("Fund", "LP", "SPV", "Series X of …"). A few funds will slip through and get tagged as operating.

## Tuning

All settings are in `tracker/config.py`: the venture-size range, how many days the dashboard shows (180), healthtech keywords, NYC ZIP codes, and the default role keywords.

## Running it yourself

```
pip install -r requirements.txt
export SEC_USER_AGENT="Your Name you@example.com"
python -m tracker.run --days 3
python -m pytest tests     # parser and filter tests
```

Data lives in `data/` (full records and which filings were already read) and `docs/data/` (what the dashboard loads).
