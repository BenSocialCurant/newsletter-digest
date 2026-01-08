#!/bin/bash

# Set PATH for Homebrew binaries (needed for node/claude when run via launchd)
export PATH="/opt/homebrew/bin:$PATH"

# Navigate to project directory
cd ~/Claude\ Code/gmail_llm

# Activate virtual environment if you're using one
# source venv/bin/activate

# Run the digest script (using Claude Code CLI for summarization)
/opt/miniconda3/bin/python3 main_claude_cli.py >> logs/digest.log 2>&1

# Optional: Clean up old digest files (keep last 30 days)
find summary/ -name "digest-*.md" -type f -mtime +30 -delete
