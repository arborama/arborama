#!/bin/sh
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
# Install the content gate as this clone's git pre-commit hook.
set -e
cd "$(git rev-parse --show-toplevel)"
cat > .git/hooks/pre-commit <<'HOOK'
#!/bin/sh
exec python3 tools/check_content.py --staged
HOOK
chmod +x .git/hooks/pre-commit
echo "pre-commit hook installed"
