# textscout
![CI](https://github.com/realMNohgee/textscout/actions/workflows/ci.yml/badge.svg) ![Python](https://img.shields.io/badge/python-3.9%2B-blue.svg) ![License](https://img.shields.io/badge/license-MIT-blue.svg)

Search across multiple text files at once. grep on steroids.

## Features

- **search** — Search files with a regex query
- **recent** — Search only files modified in the last N days
- **count** — Count matches per file with density stats
- Fuzzy matching via Levenshtein distance (`--fuzzy`)
- Context lines before/after each match (`--context N`)
- File glob filtering (`--glob "*.py"`)
- Sort by relevance, date, or name (`--sort-by`)
- JSON output (`--format json`)
- Zero dependencies — Python 3 stdlib only

## Installation

```bash
# Clone and run directly
git clone git@github.com:realMNohgee/textscout.git
cd textscout
python3 textscout.py --help
```

Or copy `textscout.py` anywhere on your PATH.

## Usage

### Search
```bash
# Basic regex search
python3 textscout.py search "TODO" ./src

# Case-insensitive search
python3 textscout.py search -i "error" /var/log

# Fuzzy matching (typo-tolerant)
python3 textscout.py search --fuzzy "configuraiton" ./config

# With context lines
python3 textscout.py search --context 2 "def main" ./src

# Filter by file pattern
python3 textscout.py search --glob "*.py" "import os" ./src

# Sort by modification date
python3 textscout.py search --sort-by date "TODO" ./src

# JSON output
python3 textscout.py search --format json "TODO" ./src
```

### Recent files
```bash
# Search files modified in the last 3 days
python3 textscout.py recent --days 3 "hotfix" ./src
```

### Count matches
```bash
# Count matches per file
python3 textscout.py count "TODO" ./src

# Count with JSON output
python3 textscout.py count --format json "FIXME" ./src
```

## License

MIT — see [LICENSE](LICENSE)

---

Built with ❤️ — find more tools at [hermtica.com/marketplace](https://hermtica.com/marketplace)
