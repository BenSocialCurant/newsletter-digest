#!/bin/bash

# Navigate to project directory
cd ~/gmail_llm

# Activate virtual environment if you're using one
# source venv/bin/activate

# Run the digest script (using Claude Code CLI for summarization)
/opt/miniconda3/bin/python3 main_claude_cli.py >> logs/digest.log 2>&1

# Optional: Clean up old digest files (keep last 30 days)
find summary/ -name "digest-*.md" -type f -mtime +30 -delete
