"""Tests for linked-worktree support and upstream-aware PR lookup.

Covers two real-world failures:
1. PR lookup used the local branch name, so a local branch named
   `feature/x-3` tracking `origin/feature/x` never found its PR.
2. `_check_existing_workflow` always ran `git checkout main`, which is
   impossible in a linked worktree when main is checked out elsewhere.
"""

import subprocess
from unittest.mock import MagicMock

import pytest

from gitaut.error_handler import GitOperationError
from gitaut.git_operations import GitOperations
from gitaut.github_client import PRState
from gitaut.orchestrator import Orchestrator


def run(cmd, cwd):
    subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True)


@pytest.fixture
def repo(tmp_path):
    """Bare remote + main checkout on `main` + linked worktree whose local
    branch `feature/one-3` tracks `origin/feature/one` (names differ)."""
    remote = tmp_path / 'remote.git'
    run(['git', 'init', '--bare', str(remote)], tmp_path)

    work = tmp_path / 'work'
    run(['git', 'clone', str(remote), str(work)], tmp_path)
    run(['git', 'config', 'user.email', 'test@test'], work)
    run(['git', 'config', 'user.name', 'test'], work)
    (work / 'f.txt').write_text('x')
    run(['git', 'add', '.'], work)
    run(['git', 'commit', '-m', 'init'], work)
    run(['git', 'branch', '-M', 'main'], work)
    run(['git', 'push', '-u', 'origin', 'main'], work)
    run(['git', 'push', 'origin', 'main:feature/one'], work)
    run(['git', 'fetch', 'origin'], work)

    wt = tmp_path / 'wt'
    run(['git', 'worktree', 'add', '--track', '-b', 'feature/one-3',
         str(wt), 'origin/feature/one'], work)
    run(['git', 'config', 'user.email', 'test@test'], wt)
    run(['git', 'config', 'user.name', 'test'], wt)
    return work, wt


def make_git_ops():
    return GitOperations(MagicMock(), dry_run=False)


def make_orchestrator(github_client):
    orch = Orchestrator(logger=MagicMock())
    orch.git_ops = make_git_ops()
    orch.github_client = github_client
    return orch


class TestGetUpstreamBranch:
    def test_returns_upstream_name_when_it_differs_from_local(self, repo, monkeypatch):
        _, wt = repo
        monkeypatch.chdir(wt)
        assert make_git_ops().get_upstream_branch() == 'feature/one'

    def test_returns_none_without_upstream(self, repo, monkeypatch):
        work, _ = repo
        run(['git', 'checkout', '-b', 'no-upstream'], work)
        monkeypatch.chdir(work)
        assert make_git_ops().get_upstream_branch() is None


class TestInLinkedWorktree:
    def test_false_in_main_checkout(self, repo, monkeypatch):
        work, _ = repo
        monkeypatch.chdir(work)
        assert make_git_ops().in_linked_worktree() is False

    def test_true_in_linked_worktree(self, repo, monkeypatch):
        _, wt = repo
        monkeypatch.chdir(wt)
        assert make_git_ops().in_linked_worktree() is True


class TestPushDivergentUpstreamName:
    def test_push_targets_tracked_branch_not_local_name(self, repo, monkeypatch):
        work, wt = repo
        monkeypatch.chdir(wt)
        (wt / 'g.txt').write_text('y')
        run(['git', 'add', '.'], wt)
        run(['git', 'commit', '-m', 'change'], wt)

        make_git_ops().push('feature/one-3', set_upstream=False)

        remote_heads = subprocess.run(
            ['git', 'ls-remote', '--heads', 'origin'],
            cwd=wt, capture_output=True, text=True, check=True).stdout
        local_sha = subprocess.run(
            ['git', 'rev-parse', 'HEAD'],
            cwd=wt, capture_output=True, text=True, check=True).stdout.strip()
        assert f'{local_sha}\trefs/heads/feature/one' in remote_heads
        assert 'feature/one-3' not in remote_heads


class TestCheckExistingWorkflowInWorktree:
    def test_pr_lookup_uses_upstream_name(self, repo, monkeypatch):
        _, wt = repo
        monkeypatch.chdir(wt)
        github = MagicMock()
        github.get_pull_request_state.return_value = PRState.OPEN

        make_orchestrator(github)._check_existing_workflow()

        github.get_pull_request_state.assert_called_once_with('feature/one')

    def test_stays_on_current_branch_and_continues(self, repo, monkeypatch):
        _, wt = repo
        monkeypatch.chdir(wt)
        github = MagicMock()
        github.get_pull_request_state.return_value = PRState.OPEN

        result = make_orchestrator(github)._check_existing_workflow()

        assert result == 'feature/one-3'
        current = subprocess.run(
            ['git', 'branch', '--show-current'],
            cwd=wt, capture_output=True, text=True, check=True).stdout.strip()
        assert current == 'feature/one-3'

    def test_not_found_pr_also_stays_on_branch(self, repo, monkeypatch):
        _, wt = repo
        monkeypatch.chdir(wt)
        github = MagicMock()
        github.get_pull_request_state.return_value = PRState.NOT_FOUND

        result = make_orchestrator(github)._check_existing_workflow()

        assert result == 'feature/one-3'

    def test_merged_pr_in_worktree_raises_clear_error(self, repo, monkeypatch):
        _, wt = repo
        monkeypatch.chdir(wt)
        github = MagicMock()
        github.get_pull_request_state.return_value = PRState.MERGED

        with pytest.raises(GitOperationError, match='worktree'):
            make_orchestrator(github)._check_existing_workflow()


class TestMonitorPullRequests:
    def test_pr_lookup_uses_upstream_name(self, repo, monkeypatch):
        _, wt = repo
        monkeypatch.chdir(wt)

        def interrupt(_seconds):
            raise KeyboardInterrupt

        monkeypatch.setattr('gitaut.orchestrator.time.sleep', interrupt)
        github = MagicMock()
        github.get_pull_request_state.return_value = PRState.OPEN

        make_orchestrator(github)._monitor_pull_requests()

        assert github.get_pull_request_state.call_args_list[0].args == ('feature/one',)

    def test_merged_pr_in_worktree_deletes_remote_and_exits(self, repo, monkeypatch):
        _, wt = repo
        monkeypatch.chdir(wt)
        github = MagicMock()
        github.get_pull_request_state.return_value = PRState.MERGED

        make_orchestrator(github)._monitor_pull_requests()

        current = subprocess.run(
            ['git', 'branch', '--show-current'],
            cwd=wt, capture_output=True, text=True, check=True).stdout.strip()
        assert current == 'feature/one-3'
        remote_heads = subprocess.run(
            ['git', 'ls-remote', '--heads', 'origin'],
            cwd=wt, capture_output=True, text=True, check=True).stdout
        assert 'refs/heads/feature/one' not in remote_heads

    def test_merged_pr_in_main_checkout_deletes_remote_by_upstream_name(self, repo, monkeypatch):
        work, _ = repo
        run(['git', 'checkout', '--track', '-b', 'feature/one-local',
             'origin/feature/one'], work)
        monkeypatch.chdir(work)
        github = MagicMock()
        github.get_pull_request_state.return_value = PRState.MERGED

        make_orchestrator(github)._monitor_pull_requests()

        current = subprocess.run(
            ['git', 'branch', '--show-current'],
            cwd=work, capture_output=True, text=True, check=True).stdout.strip()
        assert current == 'main'
        local_branches = subprocess.run(
            ['git', 'branch', '--list'],
            cwd=work, capture_output=True, text=True, check=True).stdout
        assert 'feature/one-local' not in local_branches
        remote_heads = subprocess.run(
            ['git', 'ls-remote', '--heads', 'origin'],
            cwd=work, capture_output=True, text=True, check=True).stdout
        assert 'refs/heads/feature/one' not in remote_heads


class TestContinueExistingWorkflowUpstreamLookup:
    def test_pr_lookup_and_ci_use_upstream_name(self, repo, monkeypatch):
        _, wt = repo
        monkeypatch.chdir(wt)
        (wt / 'h.txt').write_text('z')
        run(['git', 'add', '.'], wt)

        github = MagicMock()
        github.get_pull_request_by_branch.return_value = MagicMock(number=31)
        github.get_pr_checks.return_value = {'status': 'success', 'pr_number': 31}
        orch = make_orchestrator(github)
        orch._initialize_modules()
        orch.git_ops = make_git_ops()
        orch.github_client = github

        assert orch._continue_existing_workflow('feature/one-3') is True

        github.get_pull_request_by_branch.assert_called_with('feature/one')
        github.get_pr_checks.assert_called_with('feature/one')
