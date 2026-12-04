"""Launcher for the MCP server by absolute path, for clients that cannot set a working directory:
    python3 /full/path/to/AI-Isekai-Development/isekai_mcp.py
(see docs/PLAY_WITH_YOUR_AI.md)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from runtime.mcp_server import main  # noqa: E402

raise SystemExit(main())
