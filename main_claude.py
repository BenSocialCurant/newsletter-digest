import os
import base64
import re
from datetime import datetime, timedelta
from email.mime.text import MIMEText
from pathlib import Path

from bs4 import BeautifulSoup
import html2text
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from dotenv import load_dotenv
import anthropic
from tenacity import retry, stop_after_attempt, wait_exponential
import requests

load_dotenv()

# Gmail API scopes
SCOPES = ['https://www.googleapis.com/auth/gmail.readonly']

# Configuration
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
DAYS_BACK = 1  # How many days back to fetch newsletters
OUTPUT_DIR = Path("./summary")
OUTPUT_DIR.mkdir(exist_ok=True)
# Email configuration
SEND_EMAIL = os.getenv("SEND_EMAIL", "false").lower() == "true"
EMAIL_TO = os.getenv("EMAIL_TO", "")
EMAIL_FROM = os.getenv("EMAIL_FROM", "")
SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")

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
    # Calculate date for query
    since_date = (datetime.now() - timedelta(days=days_back)).strftime('%Y/%m/%d')
    
    # Query for emails in the Newsletter Digest label/folder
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
        
        # Extract headers
        headers = message['payload']['headers']
        subject = next((h['value'] for h in headers if h['name'].lower() == 'subject'), 'No Subject')
        sender = next((h['value'] for h in headers if h['name'].lower() == 'from'), 'Unknown Sender')
        date = next((h['value'] for h in headers if h['name'].lower() == 'date'), '')
        
        # Extract body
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

        # Check if this part has nested parts (multipart/*)
        if 'parts' in part:
            html_body = None
            plain_body = None

            for subpart in part['parts']:
                result = find_body_recursive(subpart, prefer_html)
                if result:
                    sub_mime = subpart.get('mimeType', '')
                    # Track both HTML and plain text as we find them
                    if 'html' in sub_mime or (result and '<html' in result.lower()):
                        html_body = result
                    elif not html_body:  # Only use plain if we don't have HTML yet
                        plain_body = result

            # Prefer HTML over plain text
            return html_body or plain_body

        # This is a leaf part - extract content if it's text
        if mime_type.startswith('text/html') or mime_type.startswith('text/plain'):
            if 'body' in part and 'data' in part['body']:
                try:
                    return base64.urlsafe_b64decode(part['body']['data']).decode('utf-8')
                except Exception:
                    return None

        return None

    # Start recursive search
    body = find_body_recursive(payload) or ""

    # Also check the payload's direct body (for simple non-multipart emails)
    if not body and 'body' in payload and 'data' in payload['body']:
        try:
            body = base64.urlsafe_b64decode(payload['body']['data']).decode('utf-8')
        except Exception:
            body = ""

    # Convert HTML to plain text if needed
    if '<html' in body.lower() or '<body' in body.lower():
        h = html2text.HTML2Text()
        h.ignore_links = False
        h.ignore_images = True
        h.ignore_emphasis = False
        body = h.handle(body)

    return body

def clean_sender(sender):
    """Extract clean sender name/email from full sender string."""
    # Extract email or name from "Name <email@example.com>" format
    match = re.search(r'<(.+?)>', sender)
    if match:
        email = match.group(1)
        name = sender.split('<')[0].strip().strip('"')
        return f"{name} ({email})" if name else email
    return sender

# Minimum characters needed to consider an email as having real content
MIN_CONTENT_LENGTH = 200

@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=4, max=10))
def summarize_newsletter(newsletter_data):
    """Use local LLM via Ollama to create a detailed summary of the newsletter."""
    import requests

    subject = newsletter_data['subject']
    sender = clean_sender(newsletter_data['sender'])
    body = newsletter_data['body']

    # Check for minimum content - skip LLM call if body is too short
    body_stripped = body.strip()
    if len(body_stripped) < MIN_CONTENT_LENGTH:
        return f"**[Content extraction issue]**: Only {len(body_stripped)} characters extracted from this email. This may be a welcome/confirmation email or the content failed to extract properly."

    # Truncate body if too long
    max_chars = 50000
    if len(body) > max_chars:
        body = body[:max_chars] + "\n\n[Content truncated...]"

    prompt = f"""You are creating a detailed newsletter summary for a daily digest. The reader wants comprehensive summaries that capture the key content without needing to read the original email.

Newsletter Details:
- Subject: {subject}
- From: {sender}

Newsletter Content:
{body}

IMPORTANT INSTRUCTIONS:
- ONLY summarize information that is explicitly present in the Newsletter Content above.
- DO NOT invent, fabricate, or assume any information not directly stated in the content.
- If the content appears to be a welcome email, subscription confirmation, or lacks substantive content, say so clearly and briefly describe what type of email it is.
- If you cannot find specific details to summarize, state that clearly rather than making up generic content.

Please provide a detailed summary that includes:

1. **Overview**: A 2-3 sentence overview of what this newsletter actually covers

2. **Main Topics**: Break down the key topics, themes, or sections covered (be specific - use actual details from the content)

3. **Key Insights & Takeaways**: Important points, insights, statistics, or arguments actually made (include specific details, numbers, examples FROM THE CONTENT)

4. **Notable Content**: Interesting stories, examples, case studies, or quotes actually present in the newsletter

5. **Action Items**: Any calls-to-action, announcements, events, or things the reader should know about

Format your response in clean markdown with headers. Be thorough but concise - aim for a summary that takes 2-4 minutes to read depending on the newsletter's length and complexity. If the newsletter is short or simple, adjust accordingly.

Write in a clear, engaging style that makes the summary enjoyable to read."""

    try:
        print(f"  Calling Ollama (llama3.2:3b)...")
        
        # Call Ollama API
        response = requests.post(
            'http://localhost:11434/api/generate',
            json={
                'model': 'llama3.2:3b',
                'prompt': prompt,
                'stream': False,
                'options': {
                    'temperature': 0.7,
                    'top_p': 0.9,
                }
            },
            timeout=180  # 3 minute timeout for local model
        )
        
        if response.status_code == 200:
            result = response.json()
            summary = result['response']
            return summary
        else:
            print(f"  Error from Ollama: {response.status_code}")
            return f"**Error generating summary**: Ollama returned status {response.status_code}"
    
    except requests.exceptions.Timeout:
        print(f"  Timeout calling Ollama")
        return f"**Error generating summary**: Request timed out"
    except Exception as e:
        print(f"  Error summarizing newsletter '{subject}': {e}")
        return f"**Error generating summary**: {str(e)}"

def create_digest(newsletters_with_summaries, date):
    """Create the final markdown digest."""
    
    # Calculate estimated read time (rough estimate: 200 words per minute)
    total_words = sum(len(s['summary'].split()) for s in newsletters_with_summaries)
    read_time = max(1, round(total_words / 200))
    
    digest = f"""# Daily Newsletter Digest
**Date**: {date.strftime('%A, %B %d, %Y')}  
**Newsletters**: {len(newsletters_with_summaries)}  
**Estimated Read Time**: {read_time} minutes

---

## Table of Contents
"""
    
    # Add table of contents
    for i, item in enumerate(newsletters_with_summaries, 1):
        digest += f"{i}. [{item['subject']}](#{i}-{item['subject'].lower().replace(' ', '-')})\n"
    
    digest += "\n---\n\n"
    
    # Add each newsletter summary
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
        # Create message
        msg = MIMEMultipart('alternative')
        msg['Subject'] = f"Newsletter Digest - {date.strftime('%B %d, %Y')}"
        msg['From'] = EMAIL_FROM
        msg['To'] = EMAIL_TO
        
        # Convert markdown to HTML for better email formatting
        html_content = f"""
        <html>
          <head>
            <style>
              body {{ font-family: Arial, sans-serif; line-height: 1.6; max-width: 800px; margin: 0 auto; padding: 20px; }}
              h1 {{ color: #333; border-bottom: 2px solid #333; padding-bottom: 10px; }}
              h2 {{ color: #555; margin-top: 30px; }}
              hr {{ border: 1px solid #ddd; margin: 20px 0; }}
              code {{ background: #f4f4f4; padding: 2px 5px; border-radius: 3px; }}
            </style>
          </head>
          <body>
            <div style="white-space: pre-wrap;">{digest_content}</div>
          </body>
        </html>
        """
        
        # Attach both plain text and HTML versions
        part1 = MIMEText(digest_content, 'plain')
        part2 = MIMEText(html_content, 'html')
        msg.attach(part1)
        msg.attach(part2)
        
        # Send email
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

def main():
    print("Starting Newsletter Digest Generator...")
    print(f"Using Ollama (llama3.2:3b) for summarization")  
    
    # Check for API key
    if not ANTHROPIC_API_KEY:
        print("ERROR: ANTHROPIC_API_KEY not found in environment variables!")
        print("Please create a .env file with your API key:")
        print("ANTHROPIC_API_KEY=your-api-key-here")
        return
    
    # Get Gmail service
    service = get_gmail_service()
    
    # Fetch newsletters
    messages = get_newsletters(service, days_back=DAYS_BACK)
    
    if not messages:
        print("No newsletters found for the specified time period.")
        return
    
    # Process each newsletter
    newsletters_with_summaries = []
    
    for i, msg in enumerate(messages, 1):
        print(f"\nProcessing newsletter {i}/{len(messages)}...")
        
        # Get email content
        email_data = get_email_content(service, msg['id'])
        if not email_data:
            continue
        
        print(f"  Subject: {email_data['subject'][:60]}...")
        print(f"  From: {clean_sender(email_data['sender'])}")
        
        # DEBUG: Log extracted body length and preview for problematic emails
        body_len = len(email_data['body'])
        print(f"  Body extracted: {body_len} chars")
        if body_len < 1000 or 'politico' in email_data['sender'].lower() or 'axios' in email_data['sender'].lower():
            debug_file = OUTPUT_DIR / "debug_extraction.log"
            with open(debug_file, 'a', encoding='utf-8') as f:
                f.write(f"\n{'='*80}\n")
                f.write(f"Subject: {email_data['subject']}\n")
                f.write(f"From: {email_data['sender']}\n")
                f.write(f"Body length: {body_len} chars\n")
                f.write(f"Body preview (first 2000 chars):\n{email_data['body'][:2000]}\n")
                f.write(f"{'='*80}\n")

        # Generate summary
        print("  Generating summary...")
        summary = summarize_newsletter(email_data)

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
    filename = OUTPUT_DIR / f"digest-{today.strftime('%Y-%m-%d')}.md"
    with open(filename, 'w', encoding='utf-8') as f:
        f.write(digest)
    
    print(f"\n✓ Digest saved to: {filename}")
    print(f"\nTotal newsletters: {len(newsletters_with_summaries)}")
    
    # Calculate and display stats
    total_words = sum(len(s['summary'].split()) for s in newsletters_with_summaries)
    read_time = max(1, round(total_words / 200))
    print(f"Estimated read time: {read_time} minutes")
    
    # Send email if configured
    if SEND_EMAIL:
        send_digest_email(digest, today)

if __name__ == "__main__":
    main()
