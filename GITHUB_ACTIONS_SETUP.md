# Setting up automatic Mac builds with GitHub Actions

This makes GitHub build ProRisk for Mac **for you**, on both Intel and Apple
Silicon, every time you release. No Mac needed on your side. Nothing for users
to install. You set it up once.

---

## What you're about to do (the whole picture)

1. Put the app's **source files** into your `prorisk-app` repository.
2. Add **one workflow file** (`build-macos.yml`) that tells GitHub how to build.
3. Push a version tag. GitHub spins up an Intel Mac and an Apple Silicon Mac in
   the cloud, builds both, and attaches the two zips to your release.

After setup, releasing a new Mac version is just: `git tag v1.0.3 && git push origin v1.0.3`.

---

## Step 1 — Put the source files in the repo

Your `prorisk-app` repo needs to contain the files GitHub will build from. In
the **root** of the repo, add:

- `prorisk_app_20.py`
- `ProRisk_engine.py`
- `license_client.py`
- `chart_export.py`
- `atrisk_import.py`
- `ProRisk_mac.spec`
- `icon_256px_preview.png`

(These are the same files you built with locally — they're in the zip alongside
this file.)

> If your repo currently only holds releases and not source code, that's fine —
> just add these files to it. If you'd rather not make the source public,
> see "A note on private repos" at the end.

Commit and push them:

```
git add prorisk_app_20.py ProRisk_engine.py license_client.py chart_export.py atrisk_import.py ProRisk_mac.spec icon_256px_preview.png
git commit -m "Add source files for macOS build"
git push
```

## Step 2 — Add the workflow file

The workflow must live at an exact path: `.github/workflows/build-macos.yml`
inside your repo. From the repo folder:

```
mkdir -p .github/workflows
cp build-macos.yml .github/workflows/build-macos.yml
git add .github/workflows/build-macos.yml
git commit -m "Add macOS build workflow"
git push
```

## Step 3 — Run your first build

Two ways to trigger it:

**Option A — from the website (easiest first time):**
1. Go to your repo on github.com
2. Click the **Actions** tab
3. Click **Build ProRisk for macOS** on the left
4. Click **Run workflow** → **Run workflow**

Watch it run. Two jobs appear — one Intel, one Apple Silicon. Each takes about
5–10 minutes. Green check = success.

**Option B — by tagging a release (this is how you'll do it normally):**
```
git tag v1.0.2
git push origin v1.0.2
```
This builds AND attaches both zips to the v1.0.2 release automatically.

## Step 4 — Get the built apps

- **If you triggered by tag:** the two zips are already attached to your release
  — `ProRisk-mac-intel.zip` and `ProRisk-mac-apple-silicon.zip`.
- **If you triggered manually:** open the finished run in the Actions tab and
  download them from the **Artifacts** section at the bottom.

## Step 5 — Check the architectures came out right

Open each finished job's log and look at the "check its architecture" step:
- The **intel** job should show `x86_64`
- The **apple-silicon** job should show `arm64`

If they match, you're done. The Intel one runs on all Macs (Apple Silicon via
Rosetta); the Apple Silicon one is native-fast on M-series.

---

## What to put on your website

You now have two files. Simplest approach that covers everyone:

- **Offer the Intel build as the main "Download for Mac"** — it runs on *every*
  Mac (Intel natively, Apple Silicon through Rosetta). One button, works for all.
- Optionally add a second link, "Apple Silicon (faster)", for the native build.

Tell me which you prefer and I'll set the download page links to the exact
release filenames.

---

## A note on private repos

GitHub Actions works on private repos too (with a generous free minutes
allowance). If you don't want your source code public, make the repo private —
the workflow runs exactly the same. Note that macOS runners use more of your
free minutes than Linux ones, but for occasional release builds you'll stay
well within the free tier.

---

## Common issues

**"no app produced" / build fails on one arch** — open that job's log, scroll to
the red step, and send me the error. Usually a missing hidden import, which is a
one-line fix in the spec.

**The workflow doesn't appear in the Actions tab** — the file must be at exactly
`.github/workflows/build-macos.yml`. Check the path and that you pushed it.

**"Resource not accessible by integration"** — the workflow needs write
permission to attach files to releases. It's already set in the file
(`permissions: contents: write`), but confirm your repo's Settings → Actions →
Workflow permissions allows read/write.
