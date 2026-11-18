#!/usr/bin/env python
"""Runs each hook as Claude Code does: JSON on stdin, exit code out."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from typing import Any, Dict, List

HOOKS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EM_DASH = '\u2014'
# Empty template and hooks path keep global git hooks out of test repos.
GIT = ['git', '-c', 'user.name=t', '-c', 'user.email=t@t',
       '-c', 'core.hooksPath=/dev/null']


def run_hook(script: str, event: Dict[str, Any], args: List[str] = (),
             env: Dict[str, str] = None) -> subprocess.CompletedProcess:
  return subprocess.run(
      ['python3', os.path.join(HOOKS, script), *args],
      input=json.dumps(event), capture_output=True, text=True,
      env=env, check=False)


def scratch_dir(case: unittest.TestCase) -> str:
  path = tempfile.mkdtemp()
  case.addCleanup(shutil.rmtree, path, ignore_errors=True)
  return path


def make_repo(case: unittest.TestCase) -> str:
  root = scratch_dir(case)
  subprocess.run(['git', 'init', '-q', '--template=', root], check=True)
  return root


def commit(root: str, message: str, date: str = None) -> None:
  env = dict(os.environ)
  if date:
    env['GIT_COMMITTER_DATE'] = date
  subprocess.run([*GIT, '-C', root, 'commit', '-q', '--allow-empty',
                  '-m', message], check=True, env=env)


class DashGuardTest(unittest.TestCase):

  def test_new_dash_is_refused(self) -> None:
    event = {'tool_name': 'Edit', 'tool_input': {
        'file_path': 'a.md', 'old_string': 'x', 'new_string': f'a {EM_DASH} b'}}
    result = run_hook('dash_guard.py', event)
    self.assertEqual(result.returncode, 2)
    self.assertIn('adds 1 em or en dash', result.stderr)

  def test_existing_dash_passes(self) -> None:
    line = f'old {EM_DASH} line'
    event = {'tool_name': 'Edit', 'tool_input': {
        'file_path': 'a.md', 'old_string': line, 'new_string': line + '!'}}
    self.assertEqual(run_hook('dash_guard.py', event).returncode, 0)

  def test_write_over_file_counts_its_dashes(self) -> None:
    path = os.path.join(scratch_dir(self), 'a.md')
    with open(path, 'w', encoding='utf-8') as handle:
      handle.write(f'one {EM_DASH} two')
    event = {'tool_name': 'Write', 'tool_input': {
        'file_path': path, 'content': f'one {EM_DASH} two, three'}}
    self.assertEqual(run_hook('dash_guard.py', event).returncode, 0)

  def test_multi_edit_adding_dash_is_refused(self) -> None:
    event = {'tool_name': 'MultiEdit', 'tool_input': {'file_path': 'a.md',
        'edits': [{'old_string': 'a', 'new_string': 'b'},
                  {'old_string': 'c', 'new_string': f'c {EM_DASH} d'}]}}
    self.assertEqual(run_hook('dash_guard.py', event).returncode, 2)


class CommitGuardTest(unittest.TestCase):

  def setUp(self) -> None:
    self.root = make_repo(self)

  def check(self, command: str = 'git commit -m x') -> subprocess.CompletedProcess:
    event = {'cwd': self.root, 'tool_input': {'command': command}}
    return run_hook('commit_guard.py', event)

  def test_good_message_passes(self) -> None:
    commit(self.root, 'Coalesce token refreshes\n\nTwo racing requests each refreshed.')
    self.assertEqual(self.check().returncode, 0)

  def test_bad_message_lists_each_problem(self) -> None:
    commit(self.root, 'fix: fixed it.\nno blank line')
    result = self.check()
    self.assertEqual(result.returncode, 2)
    self.assertIn('starts lowercase', result.stderr)
    self.assertIn('ends with a period', result.stderr)
    self.assertIn('no blank line', result.stderr)

  def test_past_tense_and_long_body(self) -> None:
    commit(self.root, 'Fixed token race\n\n' + 'word ' * 20)
    result = self.check()
    self.assertIn('past tense', result.stderr)
    self.assertIn('body lines 3 pass 72', result.stderr)

  def test_attribution_is_refused(self) -> None:
    commit(self.root, 'Add thing\n\nCo-Authored-By: Claude <noreply@anthropic.com>')
    self.assertIn('attribution', self.check().stderr)

  def test_old_commit_is_ignored(self) -> None:
    commit(self.root, 'fix: old.', date='2020-01-01T00:00:00')
    self.assertEqual(self.check().returncode, 0)

  def test_other_commands_are_ignored(self) -> None:
    commit(self.root, 'fix: bad.')
    self.assertEqual(self.check('git status').returncode, 0)


class LeftoversTest(unittest.TestCase):

  def setUp(self) -> None:
    self.root = make_repo(self)
    self.env = dict(os.environ, CLAUDE_PLUGIN_DATA=scratch_dir(self))
    self.event = {'cwd': self.root, 'session_id': 's1'}
    self.touch('before.txt')
    self.touch('node_modules/old/index.js')
    with open(os.path.join(self.root, '.gitignore'), 'w', encoding='utf-8') as handle:
      handle.write('node_modules/\ntarget/\n')
    run_hook('leftovers.py', self.event, ['snapshot'], self.env)

  def touch(self, name: str, root: str = None) -> None:
    path = os.path.join(root or self.root, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as handle:
      handle.write('x')

  def stop(self, **extra: Any) -> subprocess.CompletedProcess:
    return run_hook('leftovers.py', {**self.event, **extra}, ['check'], self.env)

  def test_new_file_is_raised_once(self) -> None:
    self.touch('scratch.py')
    first = self.stop()
    self.assertEqual(first.returncode, 2)
    self.assertIn('scratch.py', first.stderr)
    self.assertNotIn('before.txt', first.stderr)
    self.assertEqual(self.stop().returncode, 0)

  def test_clean_session_passes(self) -> None:
    self.assertEqual(self.stop().returncode, 0)

  def test_active_stop_hook_passes(self) -> None:
    self.touch('scratch.py')
    self.assertEqual(self.stop(stop_hook_active=True).returncode, 0)

  def test_new_ignored_dir_is_raised_whole(self) -> None:
    self.touch('target/debug/app')
    self.touch('target/debug/app.d')
    result = self.stop()
    self.assertEqual(result.returncode, 2)
    self.assertIn('target/  (gitignored)', result.stderr)
    self.assertNotIn('app.d', result.stderr)

  def test_growth_inside_old_ignored_dir_passes(self) -> None:
    self.touch('node_modules/new/index.js')
    self.assertEqual(self.stop().returncode, 0)

  def test_new_venv_outside_git_is_raised(self) -> None:
    plain = scratch_dir(self)
    event = {'cwd': plain, 'session_id': 's1'}
    self.touch('notes.txt', plain)
    run_hook('leftovers.py', event, ['snapshot'], self.env)
    self.touch('venv/bin/python', plain)
    result = run_hook('leftovers.py', event, ['check'], self.env)
    self.assertEqual(result.returncode, 2)
    self.assertIn('venv/', result.stderr)
    self.assertNotIn('notes.txt', result.stderr)

  def test_no_snapshot_passes(self) -> None:
    event = {'cwd': scratch_dir(self), 'session_id': 's1'}
    self.assertEqual(run_hook('leftovers.py', event, ['check'], self.env).returncode, 0)


if __name__ == '__main__':
  unittest.main()
