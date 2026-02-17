# Newsletter Digest Generator

![cover](images/cover.png)

Automatically summarize your daily newsletters into a single, scannable digest using [Claude Code CLI](https://docs.anthropic.com/en/docs/claude-code). Newsletters are fetched from a Gmail label, summarized with AI, categorized, and optionally emailed to you.

![cli](images/cli.png)

![email sample](images/email.png)

---

## What This Does

Every day, this tool:

1. Connects to your Gmail account
2. Pulls all emails from a label you choose (e.g., "Newsletter Digest")
3. Sends each newsletter to Claude (Anthropic's AI) to generate a concise summary
4. Groups the summaries by category (Politics, Tech, AI/ML, Finance, etc.)
5. Saves the digest as a Markdown file
6. Optionally emails the digest to you as a nicely formatted HTML email
7. Optionally trashes the processed emails so your inbox stays clean

The result is a single page you can read in a few minutes instead of opening dozens of emails.

---

## What You'll Need

Before starting, make sure you have:

- [ ] A **Gmail account** (any free Gmail account works)
- [ ] A **Google Cloud account** (free — you'll create one during setup)
- [ ] **Python 3.10 or higher** installed on your computer
- [ ] **Node.js 18 or higher** installed (needed for Claude Code CLI)
- [ ] A **Claude Code CLI** subscription (Anthropic Pro, Max, or Team plan) — or an Anthropic API key

---

## Step 1: Install Python

### macOS

1. Open **Terminal** (press `Cmd + Space`, type "Terminal", press Enter)
2. Check if Python is already installed:
   ```
   python3 --version
   ```
   If you see `Python 3.10` or higher, you're good — skip to Step 2.
3. If not installed, install it using Homebrew:
   ```
   /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
   brew install python
   ```

### Windows

1. Go to [python.org/downloads](https://www.python.org/downloads/)
2. Click the big yellow **"Download Python"** button
3. Run the installer
4. **IMPORTANT:** Check the box that says **"Add Python to PATH"** at the bottom of the installer
5. Click "Install Now"
6. Open **Command Prompt** (press `Win + R`, type `cmd`, press Enter) and verify:
   ```
   python --version
   ```

---

## Step 2: Clone This Repo

"Cloning" means downloading a copy of this project to your computer.

1. Open **Terminal** (macOS) or **Command Prompt** (Windows)
2. Navigate to where you want to put the project:
   ```
   cd ~/Desktop
   ```
3. Download the project:
   ```
   git clone https://github.com/BenSocialCurant/newsletter-digest.git
   cd newsletter-digest
   ```

> **Don't have git?**
> - macOS: It comes pre-installed. If prompted, click "Install" when asked about Command Line Tools.
> - Windows: Download from [git-scm.com](https://git-scm.com/downloads) and install with default settings.

---

## Step 3: Install Dependencies

Still in your terminal, inside the `gmail_llm` folder, run:

```
pip install -r requirements.txt
```

> **Note:** On some systems you may need to use `pip3` instead of `pip`. If `pip` gives an error, try:
> ```
> pip3 install -r requirements.txt
> ```

---

## Step 4: Set Up Google Cloud Project

This is the longest step, but you only need to do it once. Follow every click carefully.

### 4a. Create a Google Cloud Project

1. Go to [console.cloud.google.com](https://console.cloud.google.com/)
2. Sign in with the Gmail account whose newsletters you want to summarize
3. At the top of the page, click the project dropdown (it might say "Select a project" or show a project name)
4. In the popup, click **"New Project"** in the top-right
5. Name it something like `Newsletter Digest`
6. Click **"Create"**
7. Wait a few seconds, then make sure your new project is selected in the dropdown at the top

### 4b. Enable the Gmail API

1. In the left sidebar, click **"APIs & Services"** > **"Library"**
   - If you don't see the sidebar, click the hamburger menu (three horizontal lines) at the top-left
2. In the search bar, type **"Gmail API"**
3. Click on **"Gmail API"** in the results
4. Click the blue **"Enable"** button
5. Wait for it to enable (you'll see a dashboard appear)

### 4c. Configure the OAuth Consent Screen

1. In the left sidebar, click **"APIs & Services"** > **"OAuth consent screen"**
2. Select **"External"** and click **"Create"**
3. Fill in:
   - **App name:** `Newsletter Digest` (or anything you want)
   - **User support email:** Select your email from the dropdown
   - **Developer contact information:** Enter your email address
4. Click **"Save and Continue"**
5. On the "Scopes" page, click **"Add or Remove Scopes"**
   - Search for `Gmail API` and check the box for `https://mail.google.com/`
   - Or: manually add `https://www.googleapis.com/auth/gmail.modify`
   - Click **"Update"** at the bottom
6. Click **"Save and Continue"**
7. On the "Test users" page, click **"+ Add Users"**
   - Enter your Gmail address
   - Click **"Add"**
8. Click **"Save and Continue"**
9. Click **"Back to Dashboard"**

### 4d. Create OAuth Credentials

1. In the left sidebar, click **"APIs & Services"** > **"Credentials"**
2. At the top, click **"+ Create Credentials"** > **"OAuth client ID"**
3. For **Application type**, select **"Desktop app"**
4. Name it `Newsletter Digest` (or anything)
5. Click **"Create"**
6. A popup will show your Client ID and Client Secret — click **"Download JSON"**
7. Rename the downloaded file to `credentials.json`
8. Move `credentials.json` into your `gmail_llm` folder (the same folder as `main_claude_cli.py`)

---

## Step 5: Create a Gmail Label

You need a Gmail label (folder) where your newsletters will go. The script looks for emails in this label.

### 5a. Create the Label

1. Go to [mail.google.com](https://mail.google.com)
2. In the left sidebar, scroll down and click **"More"**
3. Click **"Create new label"**
4. Name it **`Newsletter Digest`** (this is the default the script looks for)
5. Click **"Create"**

### 5b. Set Up Filters to Auto-Label Newsletters

1. In Gmail, click the **search bar** at the top
2. Click the **filter icon** (small triangle) on the right side of the search bar
3. In the **"From"** field, enter the email address of a newsletter you subscribe to
   - For example: `newsletters@example.com`
4. Click **"Create filter"**
5. Check **"Apply the label"** and select **"Newsletter Digest"**
6. Optionally check **"Skip the inbox (Archive it)"** if you want newsletters to go directly to this label
7. Optionally check **"Also apply filter to matching conversations"** to move existing emails
8. Click **"Create filter"**

Repeat for each newsletter you want to include.

> **Tip:** You can add multiple senders in one filter by separating them with `OR`. Example:
> ```
> from:newsletter1@example.com OR from:newsletter2@example.com
> ```

---

## Step 6: Install Claude Code CLI

The Claude Code CLI is the AI tool that reads and summarizes each newsletter.

### 6a. Install Node.js

Claude Code CLI requires Node.js.

- **macOS:**
  ```
  brew install node
  ```
- **Windows:** Download from [nodejs.org](https://nodejs.org/) — click the "LTS" button and run the installer

Verify it's installed:
```
node --version
```

### 6b. Install Claude Code CLI

```
npm install -g @anthropic-ai/claude-code
```

### 6c. Log In

Run `claude` once to go through the login flow:
```
claude
```

Follow the prompts to authenticate with your Anthropic account.

> **Don't have an Anthropic account?** Sign up at [console.anthropic.com](https://console.anthropic.com/). You'll need a Pro, Max, or Team plan — or you can add API credits and use an API key instead.

---

## Step 7: Configure Environment

1. Copy the example environment file:
   ```
   cp .env.example .env
   ```
   On Windows:
   ```
   copy .env.example .env
   ```

2. Open `.env` in any text editor and fill in the values.

### Required Settings

- **`ANTHROPIC_API_KEY`** — Only needed if you're using API credits instead of a Claude Code subscription. If you're logged into Claude Code CLI with a Pro/Max/Team plan, you can leave this as-is or remove it.

### Optional: Email Delivery

If you want the digest emailed to you:

1. Set `SEND_EMAIL=true`
2. Set `EMAIL_TO` and `EMAIL_FROM` to your Gmail address
3. Set `SMTP_PASSWORD` to a Gmail App Password (see below)

### How to Create a Gmail App Password

You need an "App Password" (not your regular Gmail password) to send emails:

1. Go to [myaccount.google.com/security](https://myaccount.google.com/security)
2. Make sure **2-Step Verification** is turned on (you can't create app passwords without it)
3. Go to [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords)
4. Under "App name", type `Newsletter Digest`
5. Click **"Create"**
6. Google will show you a 16-character password (like `abcd efgh ijkl mnop`)
7. Copy this password (remove the spaces) and paste it as the `SMTP_PASSWORD` value in your `.env` file

### Optional: Auto-Trash Processed Emails

If you want processed newsletters to be automatically moved to trash after the digest is sent:

- Set `TRASH_AFTER_DIGEST=true`

This only applies when `SEND_EMAIL` is also `true` (emails are trashed only after the digest is confirmed sent).

---

## Step 8: Run It

### First Run (OAuth Authorization)

The first time you run the script, it will open your web browser to authorize access to your Gmail account.

```
python3 main_claude_cli.py
```

1. A browser window will open asking you to sign in with Google
2. You may see a warning that says "This app isn't verified" — click **"Advanced"** then **"Go to Newsletter Digest (unsafe)"**
   - This is normal for personal projects. The app is your own and only has access to your own account.
3. Click **"Allow"** to grant access
4. The browser will show a success message, and the script will continue in your terminal

This creates a `token.json` file so you won't need to do this again.

### Test Mode

To test with just 3 newsletters (to make sure everything works):

```
python3 main_claude_cli.py --test
```

### Full Run

```
python3 main_claude_cli.py
```

The digest will be saved to `summary/digest-YYYY-MM-DD-claude.md`.

---

## Step 9: Automate It (Optional)

### macOS / Linux (cron)

1. Open your crontab:
   ```
   crontab -e
   ```
2. Add this line to run every day at 8 AM:
   ```
   0 8 * * * /path/to/gmail_llm/run_daily_digest.sh
   ```
   Replace `/path/to/gmail_llm` with the actual path to your project folder.

3. Edit `run_daily_digest.sh` and update the `PROJECT_DIR` variable at the top to match your setup.

> **Tip:** Make sure the script is executable:
> ```
> chmod +x run_daily_digest.sh
> ```

### Windows (Task Scheduler)

1. Open **Task Scheduler** (search for it in the Start menu)
2. Click **"Create Basic Task"**
3. Name it `Newsletter Digest`, click Next
4. Select **"Daily"**, click Next
5. Set the time (e.g., 8:00 AM), click Next
6. Select **"Start a program"**, click Next
7. For the program, enter: `python3`
8. For arguments, enter: `C:\path\to\gmail_llm\main_claude_cli.py`
9. For "Start in", enter: `C:\path\to\gmail_llm`
10. Click Finish

---

## Customization

### Change the Gmail Label

By default, the script looks for emails labeled `Newsletter Digest`. To change this, edit `main_claude_cli.py` and find this line:

```python
query = f'label:"Newsletter Digest" after:{since_date}'
```

Replace `Newsletter Digest` with your label name.

### Change How Many Days Back to Look

Edit `main_claude_cli.py` and change:

```python
DAYS_BACK = 1
```

Set it to `2`, `3`, etc., to look further back.

### Change the Summary Categories

The categories (Politics, Tech, AI/ML, etc.) are defined in the prompt inside `summarize_with_claude_cli()`. You can edit the `CATEGORY:` line in the prompt to add, remove, or rename categories. Also update the `category_map` dictionary in `parse_summary_and_category()` to match.

### Change the Summary Format

The summary format (Smart Brevity style) is defined in the prompt inside `summarize_with_claude_cli()`. You can change the prompt to use any format you prefer.

### Change the AI Model

The script uses `haiku` (fastest, cheapest Claude model) by default. To change it, find this line:

```python
['claude', '--model', 'haiku', '-p', prompt],
```

Replace `haiku` with `sonnet` (more capable) or `opus` (most capable, slowest).

---

## Troubleshooting

### "Claude CLI not found"

Make sure Claude Code CLI is installed and in your PATH:
```
npm install -g @anthropic-ai/claude-code
claude --version
```

If installed but not found, you may need to add the npm global bin directory to your PATH.

### "credentials.json not found"

Make sure you downloaded the OAuth credentials from Google Cloud Console (Step 4d) and renamed the file to `credentials.json` in the project folder.

### "Token has been expired or revoked"

Delete `token.json` and run the script again — it will re-open the browser for authorization:
```
rm token.json
python3 main_claude_cli.py
```

### "This app isn't verified" warning in browser

This is normal for personal OAuth apps. Click "Advanced" > "Go to Newsletter Digest (unsafe)" to proceed.

### "No newsletters found"

- Make sure you have emails in the `Newsletter Digest` label in Gmail
- Check that your Gmail filters are correctly applying the label
- Try increasing `DAYS_BACK` in `main_claude_cli.py`

### "Error sending email"

- Make sure `SEND_EMAIL=true` in your `.env`
- Verify your Gmail App Password is correct (no spaces)
- Make sure 2-Step Verification is enabled on your Google account

### Script runs but summaries are empty or say "[Error]"

- Make sure you're logged into Claude Code CLI (`claude` in your terminal)
- If using an API key, verify it's correct in `.env`
- Check that your Anthropic account has available credits

---

## How It Works

```
┌─────────────────────────────────────────────────────────┐
│                    Gmail Account                        │
│                                                         │
│  ┌─────────────────────────────────┐                    │
│  │  "Newsletter Digest" Label      │                    │
│  │  ┌───────┐ ┌───────┐ ┌───────┐ │                    │
│  │  │Email 1│ │Email 2│ │Email 3│ │                    │
│  │  └───────┘ └───────┘ └───────┘ │                    │
│  └──────────────┬──────────────────┘                    │
└─────────────────┼───────────────────────────────────────┘
                  │ Gmail API
                  ▼
┌─────────────────────────────────────────────────────────┐
│  main_claude_cli.py                                     │
│                                                         │
│  1. Fetch emails from label                             │
│  2. Extract text content (HTML → plain text)            │
│  3. Filter out welcome/confirmation emails              │
│  4. Send each email to Claude Code CLI for summary      │
│  5. Parse summaries + categorize                        │
│  6. Group by category, generate digest                  │
│  7. Save as Markdown file                               │
│  8. (Optional) Email digest + trash processed emails    │
└─────────────────────────────────────────────────────────┘
                  │
                  ▼
┌─────────────────────────────────────────────────────────┐
│  Output: summary/digest-2025-01-15-claude.md            │
│                                                         │
│  # Daily Newsletter Digest                              │
│  ## Politics                                            │
│    - Summary of political newsletter...                 │
│  ## Tech                                                │
│    - Summary of tech newsletter...                      │
│  ## AI/ML                                               │
│    - Summary of AI newsletter...                        │
└─────────────────────────────────────────────────────────┘
```

---

## Credits

Originally inspired by [isafulf/inbox_cleaner](https://github.com/isafulf/inbox_cleaner). Rewritten to use [Claude Code CLI](https://docs.anthropic.com/en/docs/claude-code) for summarization instead of OpenAI.
