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
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from dotenv import load_dotenv

load_dotenv()

# Gmail API scopes
SCOPES = ['https://www.googleapis.com/auth/gmail.readonly']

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

    # Build the prompt
    prompt = f"""Summarize this newsletter for a daily digest. Be specific and use details from the actual content.

Newsletter: {subject}
From: {sender}

Content:
{body}

---

Provide a summary with these sections:
1. **Overview**: 2-3 sentences on what this newsletter covers
2. **Main Topics**: Key topics with specific details from the content
3. **Key Insights**: Important points, statistics, or arguments (use actual details)
4. **Notable Content**: Interesting stories, quotes, or examples
5. **Action Items**: Any calls-to-action or announcements

IMPORTANT: Only include information actually present in the content above. If this is just a welcome/confirmation email, say so briefly."""

    try:
        print(f"  Calling Claude Code CLI...")

        # Write prompt to temp file to avoid shell escaping issues
        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
            f.write(prompt)
            prompt_file = f.name

        try:
            # Call claude with --print flag for non-interactive output
            result = subprocess.run(
                ['claude', '--print', '-p', prompt],
                capture_output=True,
                text=True,
                timeout=120
            )

            if result.returncode == 0:
                return result.stdout.strip()
            else:
                error_msg = result.stderr.strip() or "Unknown error"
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


def create_digest(newsletters_with_summaries, date):
    """Create the final markdown digest."""
    total_words = sum(len(s['summary'].split()) for s in newsletters_with_summaries)
    read_time = max(1, round(total_words / 200))

    digest = f"""# Daily Newsletter Digest
**Date**: {date.strftime('%A, %B %d, %Y')}
**Newsletters**: {len(newsletters_with_summaries)}
**Estimated Read Time**: {read_time} minutes

---

## Table of Contents
"""

    for i, item in enumerate(newsletters_with_summaries, 1):
        digest += f"{i}. [{item['subject']}](#{i}-{item['subject'].lower().replace(' ', '-')})\n"

    digest += "\n---\n\n"

    for i, item in enumerate(newsletters_with_summaries, 1):
        digest += f"""## {i}. {item['subject']}
**From**: {item['sender']}
**Date**: {item['date']}

{item['summary']}

---

"""

    return digest


def send_digest_email(digest_content, date):
    """Send the digest via email."""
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

        html_content = f"""
        <html>
          <head>
            <style>
              body {{ font-family: Arial, sans-serif; line-height: 1.6; max-width: 800px; margin: 0 auto; padding: 20px; }}
              h1 {{ color: #333; border-bottom: 2px solid #333; padding-bottom: 10px; }}
              h2 {{ color: #555; margin-top: 30px; }}
              hr {{ border: 1px solid #ddd; margin: 20px 0; }}
            </style>
          </head>
          <body>
            <div style="white-space: pre-wrap;">{digest_content}</div>
          </body>
        </html>
        """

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

    for i, msg in enumerate(messages, 1):
        print(f"\nProcessing newsletter {i}/{len(messages)}...")

        email_data = get_email_content(service, msg['id'])
        if not email_data:
            continue

        print(f"  Subject: {email_data['subject'][:60]}...")
        print(f"  From: {clean_sender(email_data['sender'])}")
        print(f"  Body: {len(email_data['body'])} chars")

        # Generate summary using Claude CLI
        summary = summarize_with_claude_cli(email_data)

        newsletters_with_summaries.append({
            'subject': email_data['subject'],
            'sender': clean_sender(email_data['sender']),
            'date': email_data['date'],
            'summary': summary
        })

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

    total_words = sum(len(s['summary'].split()) for s in newsletters_with_summaries)
    read_time = max(1, round(total_words / 200))
    print(f"Estimated read time: {read_time} minutes")

    if SEND_EMAIL:
        send_digest_email(digest, today)


if __name__ == "__main__":
    import sys
    test_mode = "--test" in sys.argv
    main(test_mode=test_mode)
