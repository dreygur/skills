#!/usr/bin/env python
"""Checks the commit Claude just made against dreygur's commit format.

Reads the message back from git instead of parsing the command, so -m, -F
and heredocs are checked the same way. A commit older than FRESH_SECONDS
is someone else's and is left alone.
"""
import re
import subprocess
import time
from typing import List, Optional, Tuple

from shared import block, count_dashes, read_event

SUBJECT_MAX = 72
BODY_MAX = 72
FRESH_SECONDS = 120
COMMIT_COMMAND = re.compile(r'\bgit\b[^|;&]*\bcommit\b')
ATTRIBUTION = re.compile(
    r'co-authored-by:.*(claude|anthropic)|generated (with|by) .*claude',
    re.IGNORECASE)
PAST_TENSE = {
    'added', 'changed', 'created', 'deleted', 'fixed', 'implemented',
    'improved', 'moved', 'refactored', 'removed', 'renamed', 'updated',
}
REASON = ('[-] The commit you just made breaks dreygur\'s format:\n{problems}\n'
          'Fix it with git commit --amend.')


def _last_commit(cwd: str) -> Optional[Tuple[int, str]]:
  result = subprocess.run(
      ['git', '-C', cwd, 'log', '-1', '--format=%ct%n%B'],
      capture_output=True, text=True, check=False)
  if result.returncode != 0:
    return None

  stamp, _, message = result.stdout.partition('\n')
  return int(stamp), message.rstrip('\n')


def _subject_problems(subject: str) -> List[str]:
  found = []
  if len(subject) > SUBJECT_MAX:
    found.append(f'subject is {len(subject)} chars; aim under 50, never over 72')
  if subject[:1].islower():
    found.append('subject starts lowercase; capitalize it, no "fix:" prefix')
  if subject.endswith('.'):
    found.append('subject ends with a period')
  if subject.split(' ', 1)[0].lower() in PAST_TENSE:
    found.append('subject is past tense; write "Fix", not "Fixed"')
  return found


def _body_problems(lines: List[str]) -> List[str]:
  found = []
  if len(lines) > 1 and lines[1].strip():
    found.append('no blank line between subject and body')

  # A line with no spaces is a URL or a path; wrapping would break it.
  long_lines = [
      str(number) for number, line in enumerate(lines[2:], start=3)
      if len(line) > BODY_MAX and ' ' in line
  ]
  if long_lines:
    found.append(f'body lines {", ".join(long_lines)} pass 72 chars; wrap them')
  return found


def problems(message: str) -> List[str]:
  """Lists every way message breaks the commit format.

  Args:
    message: the full commit message, subject first.

  Returns:
    One line per problem; empty when the message passes.
  """
  lines = message.split('\n')
  found = _subject_problems(lines[0]) + _body_problems(lines)

  if count_dashes(message):
    found.append('em or en dash in the message')
  if ATTRIBUTION.search(message):
    found.append('agent attribution; remove it')
  return found


def main() -> None:
  """Runs as a PostToolUse hook on Bash."""
  event = read_event()
  command = event.get('tool_input', {}).get('command', '')
  if not COMMIT_COMMAND.search(command):
    return

  commit = _last_commit(event.get('cwd', '.'))
  if commit is None or time.time() - commit[0] > FRESH_SECONDS:
    return

  found = problems(commit[1])
  if not found:
    return

  block(REASON.format(problems='\n'.join(f'  {line}' for line in found)))


if __name__ == '__main__':
  main()
