#!/usr/bin/env python3
"""Newsletter digest generator using Claude Code CLI for summarization."""

import os
import base64
import re
import subprocess
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import html2text
import mistune
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from dotenv import load_dotenv

load_dotenv()

# Gmail API scopes (modify needed to trash processed emails)
SCOPES = ['https://www.googleapis.com/auth/gmail.modify']

# Configuration
DAYS_BACK = 1
OUTPUT_DIR = Path("./summary")
OUTPUT_DIR.mkdir(exist_ok=True)

# Email configuration
SEND_EMAIL = os.getenv("SEND_EMAIL", "false").lower() == "true"
EMAIL_TO = os.getenv("EMAIL_TO", "")
EMAIL_FROM = os.getenv("EMAIL_FROM", "")
SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")

# Trash processed emails after digest is sent (default: false)
TRASH_AFTER_DIGEST = os.getenv("TRASH_AFTER_DIGEST", "false").lower() == "true"

# Minimum characters needed to consider an email as having real content
MIN_CONTENT_LENGTH = 200


def get_gmail_service():
    """Authenticate and return Gmail API service."""
    creds = None
    if os.path.exists('token.json'):
        creds = Credentials.from_authorized_user_file('token.json', SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file('credentials.json', SCOPES)
            creds = flow.run_local_server(port=0)

        with open('token.json', 'w') as token:
            token.write(creds.to_json())

    return build('gmail', 'v1', credentials=creds)


def get_newsletters(service, days_back=1):
    """Fetch all emails from Newsletter Digest folder from the last N days."""
    since_date = (datetime.now() - timedelta(days=days_back)).strftime('%Y/%m/%d')
    query = f'label:"Newsletter Digest" after:{since_date}'

    print(f"Searching for emails in 'Newsletter Digest' folder since {since_date}...")

    try:
        results = service.users().messages().list(
            userId='me',
            q=query,
            maxResults=100
        ).execute()

        messages = results.get('messages', [])
        print(f"Found {len(messages)} emails")
        return messages
    except Exception as e:
        print(f"Error fetching messages: {e}")
        return []


def trash_emails(service, message_ids):
    """Move processed emails to trash."""
    if not message_ids:
        return 0

    trashed = 0
    for msg_id in message_ids:
        try:
            service.users().messages().trash(userId='me', id=msg_id).execute()
            trashed += 1
        except Exception as e:
            print(f"  Warning: Failed to trash message {msg_id}: {e}")

    return trashed


def get_email_content(service, msg_id):
    """Get the full content of an email."""
    try:
        message = service.users().messages().get(
            userId='me',
            id=msg_id,
            format='full'
        ).execute()

        headers = message['payload']['headers']
        subject = next((h['value'] for h in headers if h['name'].lower() == 'subject'), 'No Subject')
        sender = next((h['value'] for h in headers if h['name'].lower() == 'from'), 'Unknown Sender')
        date = next((h['value'] for h in headers if h['name'].lower() == 'date'), '')

        body = extract_body(message['payload'])

        return {
            'id': msg_id,
            'subject': subject,
            'sender': sender,
            'date': date,
            'body': body
        }
    except Exception as e:
        print(f"Error getting email content for {msg_id}: {e}")
        return None


def extract_body(payload):
    """Extract email body from payload, handling nested multipart messages."""

    def find_body_recursive(part, prefer_html=True):
        """Recursively search for body content in MIME parts."""
        mime_type = part.get('mimeType', '')

        if 'parts' in part:
            html_body = None
            plain_body = None

            for subpart in part['parts']:
                result = find_body_recursive(subpart, prefer_html)
                if result:
                    sub_mime = subpart.get('mimeType', '')
                    if 'html' in sub_mime or (result and '<html' in result.lower()):
                        html_body = result
                    elif not html_body:
                        plain_body = result

            return html_body or plain_body

        if mime_type.startswith('text/html') or mime_type.startswith('text/plain'):
            if 'body' in part and 'data' in part['body']:
                try:
                    return base64.urlsafe_b64decode(part['body']['data']).decode('utf-8')
                except Exception:
                    return None

        return None

    body = find_body_recursive(payload) or ""

    if not body and 'body' in payload and 'data' in payload['body']:
        try:
            body = base64.urlsafe_b64decode(payload['body']['data']).decode('utf-8')
        except Exception:
            body = ""

    if '<html' in body.lower() or '<body' in body.lower():
        h = html2text.HTML2Text()
        h.ignore_links = False
        h.ignore_images = True
        h.ignore_emphasis = False
        body = h.handle(body)

    return body


def clean_sender(sender):
    """Extract clean sender name/email from full sender string."""
    match = re.search(r'<(.+?)>', sender)
    if match:
        email = match.group(1)
        name = sender.split('<')[0].strip().strip('"')
        return f"{name} ({email})" if name else email
    return sender


# Patterns to detect welcome/confirmation emails (filter before LLM call)
WELCOME_PATTERNS = [
    r'^welcome\s+to\b',
    r'^thanks?\s+for\s+(subscribing|signing\s+up)',
    r'^confirm\s+your\s+.*subscription',
    r'^you\'?re\s+on\s+the\s+list',
    r'^action\s+required:\s+confirm',
    r'^verify\s+your\s+(email|subscription)',
    r'^please\s+confirm\s+your',
    r'^subscription\s+confirm',
    r'^you\s+.{0,10}\s+link\s+in\s+bio',  # "You 🤝 Link in Bio" style
]


def is_welcome_or_confirmation_email(subject):
    """Return True if email appears to be a welcome/confirmation email."""
    subject_lower = subject.lower().strip()
    for pattern in WELCOME_PATTERNS:
        if re.search(pattern, subject_lower, re.IGNORECASE):
            return True
    return False


def summarize_with_claude_cli(newsletter_data):
    """Use Claude Code CLI to summarize a newsletter."""
    subject = newsletter_data['subject']
    sender = clean_sender(newsletter_data['sender'])
    body = newsletter_data['body']

    # Check for minimum content
    body_stripped = body.strip()
    if len(body_stripped) < MIN_CONTENT_LENGTH:
        return f"**[Content extraction issue]**: Only {len(body_stripped)} characters extracted. This may be a welcome/confirmation email or the content failed to extract properly."

    # Truncate body if too long (Claude can handle more, but let's be reasonable)
    max_chars = 50000
    if len(body) > max_chars:
        body = body[:max_chars] + "\n\n[Content truncated...]"

    # Build the prompt - Axios-style Smart Brevity format
    prompt = f"""Summarize this newsletter using Axios-style Smart Brevity format.

Newsletter: {subject}
From: {sender}

Content:
{body}

---

Write a concise, scannable summary:

Start with a 1-2 sentence hook capturing the most newsworthy point.

**Why it matters:** One sentence on significance to the reader.

**The big picture:** 2-3 sentences of context or background.

**Key points:**
- First key point (one sentence)
- Second key point (one sentence)
- Third if needed (one sentence)

**What's next:** Implications or upcoming developments (if applicable).

**Go deeper:** Notable links or resources mentioned (if applicable).

GUIDELINES:
- Use bold lead-ins exactly as shown above
- Write flowing prose, not nested bullet lists
- Include specific names, numbers, and details from the content
- Skip any section if not applicable (e.g., skip "What's next" if there's no forward-looking content)
- If this is a welcome/confirmation email with no substantive content, return only: "[Welcome email - skipped]"
- 150-250 words maximum

At the very end, on a new line, output:
CATEGORY: [Choose ONE: Politics | Tech | AI/ML | Creator Economy | Finance | Science | Culture | World News | Other]"""

    try:
        print(f"  Calling Claude Code CLI...")

        # Write prompt to temp file to avoid shell escaping issues
        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
            f.write(prompt)
            prompt_file = f.name

        try:
            # Call claude with --print flag for non-interactive output
            # Use haiku model to conserve Pro subscription usage limits
            # Remove ANTHROPIC_API_KEY from env so claude uses Pro subscription OAuth
            env = os.environ.copy()
            env.pop('ANTHROPIC_API_KEY', None)

            result = subprocess.run(
                ['claude', '--model', 'haiku', '-p', prompt],
                capture_output=True,
                text=True,
                timeout=120,
                env=env
            )

            if result.returncode == 0:
                return result.stdout.strip()
            else:
                # Check stdout too - some errors like "Credit balance is too low" go there
                error_msg = result.stderr.strip() or result.stdout.strip() or "Unknown error"
                print(f"  Claude CLI error: {error_msg}")
                return f"**[Error]**: Claude CLI returned error: {error_msg}"

        finally:
            os.unlink(prompt_file)

    except subprocess.TimeoutExpired:
        print(f"  Timeout calling Claude CLI")
        return "**[Error]**: Claude CLI request timed out"
    except FileNotFoundError:
        print(f"  Claude CLI not found - is it installed?")
        return "**[Error]**: Claude CLI not found. Install with: npm install -g @anthropic-ai/claude-code"
    except Exception as e:
        print(f"  Error: {e}")
        return f"**[Error]**: {str(e)}"


def parse_summary_and_category(response_text):
    """Extract summary and category from Claude response."""
    lines = response_text.strip().split('\n')
    category = "Other"

    # Look for CATEGORY line at the end
    for i in range(len(lines) - 1, max(len(lines) - 5, -1), -1):
        if lines[i].strip().upper().startswith('CATEGORY:'):
            category_raw = lines[i].split(':', 1)[1].strip()
            # Normalize category
            category_map = {
                'politics': 'Politics',
                'tech': 'Tech',
                'ai/ml': 'AI/ML',
                'ai': 'AI/ML',
                'ml': 'AI/ML',
                'creator economy': 'Creator Economy',
                'finance': 'Finance',
                'science': 'Science',
                'culture': 'Culture',
                'world news': 'World News',
                'other': 'Other',
            }
            category = category_map.get(category_raw.lower(), category_raw)
            # Remove category line from summary
            lines = lines[:i]
            break

    return '\n'.join(lines).strip(), category


def create_digest(newsletters_with_summaries, date):
    """Create digest grouped by category."""
    from collections import defaultdict

    CATEGORY_ORDER = [
        'Politics', 'World News', 'Tech', 'AI/ML',
        'Creator Economy', 'Finance', 'Science', 'Culture', 'Other'
    ]

    # Group newsletters by category
    categories = defaultdict(list)
    for item in newsletters_with_summaries:
        cat = item.get('category', 'Other')
        categories[cat].append(item)

    total_words = sum(len(s['summary'].split()) for s in newsletters_with_summaries)
    read_time = max(1, round(total_words / 200))

    digest = f"""# Daily Newsletter Digest
**{date.strftime('%A, %B %d, %Y')}** | {len(newsletters_with_summaries)} newsletters | {read_time} min read

---

"""

    # Build content by category
    for cat in CATEGORY_ORDER:
        if cat not in categories or not categories[cat]:
            continue

        digest += f"# {cat}\n\n"

        for item in categories[cat]:
            digest += f"""## {item['subject']}
*{item['sender']}*

{item['summary']}

---

"""

    return digest


def markdown_to_html(md_content):
    """Convert markdown to HTML using mistune."""
    markdown = mistune.create_markdown(escape=False)
    return markdown(md_content)


def send_digest_email(digest_content, date):
    """Send the digest via email with proper HTML formatting."""
    import smtplib
    from email.mime.multipart import MIMEMultipart
    from email.mime.text import MIMEText

    if not all([EMAIL_TO, EMAIL_FROM, SMTP_PASSWORD]):
        print("Email not configured. Skipping email send.")
        return False

    try:
        msg = MIMEMultipart('alternative')
        msg['Subject'] = f"Newsletter Digest - {date.strftime('%B %d, %Y')}"
        msg['From'] = EMAIL_FROM
        msg['To'] = EMAIL_TO

        # Convert markdown to HTML
        html_body = markdown_to_html(digest_content)

        html_content = f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <style>
    body {{
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
      line-height: 1.6;
      max-width: 680px;
      margin: 0 auto;
      padding: 20px;
      color: #1a1a1a;
      background-color: #ffffff;
    }}
    h1 {{
      font-size: 24px;
      border-bottom: 2px solid #c41200;
      padding-bottom: 8px;
      margin-top: 32px;
      color: #c41200;
    }}
    h1:first-child {{
      color: #1a1a1a;
      border-bottom-color: #1a1a1a;
      margin-top: 0;
    }}
    h2 {{
      font-size: 18px;
      margin-top: 24px;
      margin-bottom: 8px;
      color: #333;
    }}
    p {{
      margin: 12px 0;
    }}
    /* Axios-style red lead-ins */
    strong {{
      color: #1a1a1a;
    }}
    p > strong:first-child {{
      color: #c41200;
    }}
    a {{
      color: #0066cc;
      text-decoration: none;
    }}
    a:hover {{
      text-decoration: underline;
    }}
    ul {{
      padding-left: 20px;
      margin: 8px 0;
    }}
    li {{
      margin: 4px 0;
    }}
    hr {{
      border: none;
      border-top: 1px solid #e0e0e0;
      margin: 24px 0;
    }}
    em {{
      color: #666;
      font-style: normal;
      font-size: 14px;
    }}
    blockquote {{
      border-left: 3px solid #c41200;
      padding-left: 16px;
      margin: 16px 0;
      color: #555;
    }}
  </style>
</head>
<body>
  {html_body}
</body>
</html>"""

        part1 = MIMEText(digest_content, 'plain')
        part2 = MIMEText(html_content, 'html')
        msg.attach(part1)
        msg.attach(part2)

        print(f"Sending email to {EMAIL_TO}...")
        with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
            server.starttls()
            server.login(EMAIL_FROM, SMTP_PASSWORD)
            server.send_message(msg)

        print("✓ Email sent successfully!")
        return True

    except Exception as e:
        print(f"Error sending email: {e}")
        return False


def main(test_mode=False):
    print("Starting Newsletter Digest Generator...")
    print("Using Claude Code CLI for summarization")
    if test_mode:
        print("*** TEST MODE: Processing only first 3 newsletters ***")
    print()

    # Get Gmail service
    service = get_gmail_service()

    # Fetch newsletters
    messages = get_newsletters(service, days_back=DAYS_BACK)

    # In test mode, limit to first 3
    if test_mode and len(messages) > 3:
        messages = messages[:3]
        print(f"(Limited to {len(messages)} for testing)")

    if not messages:
        print("No newsletters found for the specified time period.")
        return

    # Process each newsletter
    newsletters_with_summaries = []
    processed_message_ids = []  # Track all processed IDs for cleanup
    skipped_count = 0

    for i, msg in enumerate(messages, 1):
        print(f"\nProcessing newsletter {i}/{len(messages)}...")

        email_data = get_email_content(service, msg['id'])
        if not email_data:
            continue

        # Track this message as processed (will be trashed after digest sent)
        processed_message_ids.append(msg['id'])

        print(f"  Subject: {email_data['subject'][:60]}...")
        print(f"  From: {clean_sender(email_data['sender'])}")

        # Filter out welcome/confirmation emails before calling LLM
        if is_welcome_or_confirmation_email(email_data['subject']):
            print("  [Skipped] Welcome/confirmation email")
            skipped_count += 1
            continue

        print(f"  Body: {len(email_data['body'])} chars")

        # Generate summary using Claude CLI
        summary_response = summarize_with_claude_cli(email_data)

        # Parse summary and category
        summary, category = parse_summary_and_category(summary_response)

        # Skip if Claude identified it as a welcome email
        if '[welcome email' in summary.lower():
            print("  [Skipped] Identified as welcome email by Claude")
            skipped_count += 1
            continue

        newsletters_with_summaries.append({
            'subject': email_data['subject'],
            'sender': clean_sender(email_data['sender']),
            'date': email_data['date'],
            'summary': summary,
            'category': category
        })

        print(f"  Category: {category}")
        print("  ✓ Complete")

    # Create digest
    print("\nCreating digest...")
    today = datetime.now()
    digest = create_digest(newsletters_with_summaries, today)

    # Save digest
    filename = OUTPUT_DIR / f"digest-{today.strftime('%Y-%m-%d')}-claude.md"
    with open(filename, 'w', encoding='utf-8') as f:
        f.write(digest)

    print(f"\n✓ Digest saved to: {filename}")
    print(f"\nTotal newsletters: {len(newsletters_with_summaries)}")
    if skipped_count > 0:
        print(f"Skipped (welcome/confirmation): {skipped_count}")

    total_words = sum(len(s['summary'].split()) for s in newsletters_with_summaries)
    read_time = max(1, round(total_words / 200))
    print(f"Estimated read time: {read_time} minutes")

    if SEND_EMAIL:
        email_sent = send_digest_email(digest, today)

        # Trash processed emails after successful send (if enabled, not in test mode)
        if email_sent and TRASH_AFTER_DIGEST and not test_mode and processed_message_ids:
            print(f"\nCleaning up {len(processed_message_ids)} processed emails...")
            trashed = trash_emails(service, processed_message_ids)
            print(f"✓ Moved {trashed} emails to trash")
        elif test_mode and processed_message_ids:
            print(f"\n[Test mode] Would trash {len(processed_message_ids)} emails (skipped)")


if __name__ == "__main__":
    import sys
    test_mode = "--test" in sys.argv
    main(test_mode=test_mode)
