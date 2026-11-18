#!/usr/bin/env python
"""Stdin, exit and dash plumbing shared by the plugin's hooks."""
import json
import sys
from typing import Any, Dict, NoReturn

# Claude Code reads exit 2 as "refuse": stderr goes back to Claude.
BLOCK_EXIT = 2
DASHES = ('\u2014', '\u2013')


def read_event() -> Dict[str, Any]:
  """Reads the hook event Claude Code sends on stdin.

  Returns:
    The decoded event, or an empty dict when stdin is not JSON.
  """
  try:
    return json.load(sys.stdin)
  except json.JSONDecodeError:
    return {}


def count_dashes(text: str) -> int:
  """Counts em and en dashes in text.

  Args:
    text: any prose or code.

  Returns:
    How many em or en dashes it holds.
  """
  return sum(text.count(dash) for dash in DASHES)


def block(reason: str) -> NoReturn:
  """Sends reason to Claude and refuses the tool call or the stop.

  Args:
    reason: what Claude must fix, shown to it verbatim.
  """
  sys.stderr.write(reason + '\n')
  sys.exit(BLOCK_EXIT)
