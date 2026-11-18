#!/usr/bin/env python
"""Refuses file writes that add an em or en dash.

Compares dash counts before and after, so an edit to a line that already
had one passes. Only new dashes are refused.
"""
from typing import Any, Dict, Tuple

from shared import block, count_dashes, read_event

REASON = ('[-] {path}: this edit adds {count} em or en dash(es). Rewrite '
          'with a comma, colon, semicolon, parentheses or a full stop, then '
          'retry.')


def _read_file(path: str) -> str:
  # A missing or binary file has no prose dashes to keep.
  try:
    with open(path, encoding='utf-8') as handle:
      return handle.read()
  except (OSError, UnicodeDecodeError):
    return ''


def _before_after(tool: str, args: Dict[str, Any]) -> Tuple[str, str]:
  if tool == 'Write':
    return _read_file(args.get('file_path', '')), args.get('content', '')

  if tool == 'MultiEdit':
    edits = args.get('edits', [])
    before = ''.join(edit.get('old_string', '') for edit in edits)
    after = ''.join(edit.get('new_string', '') for edit in edits)
    return before, after

  return args.get('old_string', ''), args.get('new_string', '')


def main() -> None:
  """Runs as a PreToolUse hook on Write, Edit and MultiEdit."""
  event = read_event()
  args = event.get('tool_input', {})

  before, after = _before_after(event.get('tool_name', ''), args)
  added = count_dashes(after) - count_dashes(before)
  if added <= 0:
    return

  block(REASON.format(path=args.get('file_path', 'file'), count=added))


if __name__ == '__main__':
  main()
