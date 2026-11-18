#!/usr/bin/env python
"""Flags files and directories a session created and left behind.

SessionStart records what is already there; Stop compares. Gitignored
output counts too, since that is where node_modules, venv and target
land. Each new entry is raised once and then recorded, so things the task
really needs do not hold up every later turn.

  SessionStart: snapshot {a, node_modules/}
  Stop:         now      {a, node_modules/, target/, scratch.py}
                         ->  raise {target/, scratch.py}
  next Stop:    now      {a, node_modules/, target/}  ->  pass
"""
import hashlib
import os
import subprocess
import sys
import tempfile
from typing import Any, Dict, List, Optional, Set, Tuple

from shared import block, read_event

STATE_NAME = 'dreygur-leftovers'
PRIVATE_DIR_MODE = 0o700
LIST_MAX = 20
IGNORED_TAG = '  (gitignored)'
REASON = ('[!] New since this session started:\n{entries}\n'
          'Delete what you made (scratch scripts, logs, workbooks, build '
          'output, dependency dirs such as node_modules, venv or target) '
          'unless dreygur asked for it or asked to keep it. Say what you '
          'kept and why.')


def _repo_root(cwd: str) -> Optional[str]:
  result = subprocess.run(
      ['git', '-C', cwd, 'rev-parse', '--show-toplevel'],
      capture_output=True, text=True, check=False)
  if result.returncode != 0:
    return None
  return result.stdout.strip()


def _git_list(root: str, extra: List[str]) -> Set[str]:
  result = subprocess.run(
      ['git', '-C', root, 'ls-files', '--others', '--exclude-standard',
       '-z', *extra],
      capture_output=True, text=True, check=True)
  return {path for path in result.stdout.split('\0') if path}


def _repo_entries(root: str) -> Set[str]:
  # --directory folds an ignored tree into one line: node_modules/, not
  # every file under it.
  ignored = _git_list(root, ['--ignored', '--directory'])
  untracked = _git_list(root, [])
  return untracked | {path + IGNORED_TAG for path in ignored}


def _dir_entries(cwd: str) -> Set[str]:
  # Outside git there is no ignore list; top level names are enough to
  # catch a new venv or scratch file.
  entries = set()
  for name in os.listdir(cwd):
    is_dir = os.path.isdir(os.path.join(cwd, name))
    entries.add(name + '/' if is_dir else name)
  return entries


def _scan(cwd: str) -> Tuple[str, Set[str]]:
  root = _repo_root(cwd)
  if root is None:
    return cwd, _dir_entries(cwd)
  return root, _repo_entries(root)


def _state_path(session_id: str, base: str) -> str:
  # Per user, never shared /tmp: another user could plant a symlink there.
  root = os.environ.get('CLAUDE_PLUGIN_DATA') or os.path.expanduser('~/.cache')
  place = hashlib.sha1(base.encode()).hexdigest()[:12]
  return os.path.join(root, STATE_NAME, f'{session_id}-{place}.txt')


def _load(path: str) -> Optional[Set[str]]:
  if not os.path.exists(path):
    return None
  with open(path, encoding='utf-8') as handle:
    return {line for line in handle.read().split('\n') if line}


def _save(path: str, entries: Set[str]) -> None:
  directory = os.path.dirname(path)
  os.makedirs(directory, mode=PRIVATE_DIR_MODE, exist_ok=True)

  # Write beside the target, then rename: never follows a planted link.
  descriptor, temp = tempfile.mkstemp(dir=directory)
  with os.fdopen(descriptor, 'w', encoding='utf-8') as handle:
    handle.write('\n'.join(sorted(entries)))
  os.replace(temp, path)


def snapshot(event: Dict[str, Any]) -> None:
  """Records what exists when the session starts.

  Args:
    event: the SessionStart hook event.
  """
  base, entries = _scan(event.get('cwd', '.'))
  _save(_state_path(event.get('session_id', 'none'), base), entries)


def check(event: Dict[str, Any]) -> None:
  """Refuses the stop once for each entry new to this session.

  Args:
    event: the Stop hook event.
  """
  if event.get('stop_hook_active'):
    return

  base, current = _scan(event.get('cwd', '.'))
  path = _state_path(event.get('session_id', 'none'), base)
  known = _load(path)
  _save(path, current)

  # No snapshot means the session moved here midway; start counting now.
  if known is None:
    return

  new = sorted(current - known)
  if not new:
    return

  shown = '\n'.join(f'  {entry}' for entry in new[:LIST_MAX])
  if len(new) > LIST_MAX:
    shown += f'\n  ...and {len(new) - LIST_MAX} more'
  block(REASON.format(entries=shown))


def main() -> None:
  """Runs as the SessionStart (snapshot) or Stop (check) hook."""
  modes = {'snapshot': snapshot, 'check': check}
  modes[sys.argv[1]](read_event())


if __name__ == '__main__':
  main()
