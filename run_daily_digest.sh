#!/bin/bash

# Daily Newsletter Digest Runner
# Update the path below to where you cloned this repo
PROJECT_DIR="$HOME/gmail_llm"

# Navigate to project directory
cd "$PROJECT_DIR" || { echo "Project directory not found: $PROJECT_DIR"; exit 1; }

# Check if today's digest already exists (skip if so)
TODAY=$(date +%Y-%m-%d)
if [ -f "summary/digest-${TODAY}-claude.md" ]; then
    echo "$(date): Digest for ${TODAY} already exists, skipping." >> logs/digest.log
    exit 0
fi

# Only run after 7 AM
HOUR=$(date +%H)
if [ "$HOUR" -lt 7 ]; then
    echo "$(date): Before 7 AM, skipping digest." >> logs/digest.log
    exit 0
fi

# Run the digest script (using Claude Code CLI for summarization)
python3 main_claude_cli.py >> logs/digest.log 2>&1

# Optional: Clean up old digest files (keep last 30 days)
find summary/ -name "digest-*.md" -type f -mtime +30 -delete
