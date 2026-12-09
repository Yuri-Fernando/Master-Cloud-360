"""Git Disaster Recovery Lab: incidents and recoveries in a throw-away sandbox.

Everything happens inside one fresh directory (a bare ``origin`` plus Alice's and Bob's clones). Safety guards:
  * every git call runs with a ``cwd`` that must resolve inside the sandbox root (checked before each call);
  * the only remote is a filesystem path inside the same root (checked) -> no network, no real remote;
  * ``GIT_CONFIG_GLOBAL`` points to an empty file and ``GIT_CONFIG_NOSYSTEM=1`` -> the user's config, hooks,
    credentials and signing are never read;
  * the sandbox root must not be inside an existing work tree (checked with ``rev-parse``).
Destructive commands (force push, reset --hard, branch -D, ref deletion) therefore only ever touch the sandbox.

Branch protection is policy-as-code: ``POLICY`` is turned into a real ``pre-receive`` hook installed in the bare
origin (enforced by git itself), and into the equivalent GitHub REST payload, which is only written, never sent.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile

ZERO = "0" * 40
POLICY = {"protected_branches": {"main": {"allow_force_pushes": False, "allow_deletions": False,
                                          "required_approving_review_count": 1, "required_linear_history": False}},
          "protected_tags": ["v*"]}


def _force_rmtree(path: Path) -> None:
    def onerror(func, p, _exc):
        os.chmod(p, stat.S_IWRITE)  # git marks object files read-only on Windows
        func(p)
    shutil.rmtree(path, onerror=onerror)


class Sandbox:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=False)
        probe = subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=self.root, capture_output=True, text=True)
        if probe.returncode == 0:
            raise RuntimeError(f"refusing: {self.root} is inside an existing git work tree")
        cfg = self.root / ".gitconfig-empty"
        cfg.write_text("", encoding="utf-8")
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update({"GIT_CONFIG_GLOBAL": str(cfg), "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0",
                         "GIT_EDITOR": "true", "GIT_MERGE_AUTOEDIT": "no"})
        self.clock = 1_750_000_000
        self.log: list[dict] = []

    def _inside(self, path: Path) -> Path:
        p = Path(path).resolve()
        if p != self.root and self.root not in p.parents:
            raise RuntimeError(f"refusing to run git outside the sandbox: {p}")
        return p

    def git(self, where: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        cwd = self._inside(where)
        if args and args[0] in ("push", "fetch", "pull", "clone", "remote"):
            for a in args:
                if "://" in a or a.startswith("git@"):
                    raise RuntimeError(f"refusing network remote: {a}")
        self.clock += 60
        env = dict(self.env, GIT_AUTHOR_DATE=f"{self.clock} +0000", GIT_COMMITTER_DATE=f"{self.clock} +0000")
        out = subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8")
        self.log.append({"cwd": cwd.name, "cmd": " ".join(args), "rc": out.returncode})
        if check and out.returncode != 0:
            raise RuntimeError(f"git {' '.join(args)} failed: {out.stderr.strip()[-400:]}")
        return out

    def sha(self, where: Path, rev: str) -> str:
        return self.git(where, "rev-parse", rev).stdout.strip()

    def commit(self, where: Path, path: str, text: str, msg: str) -> str:
        f = self._inside(where / path)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
        self.git(where, "add", path)
        self.git(where, "commit", "-q", "-m", msg)
        return self.sha(where, "HEAD")

    def check_remote(self, clone: Path) -> None:
        url = self.git(clone, "remote", "get-url", "origin").stdout.strip()
        self._inside(Path(url))


def pre_receive_hook(policy: dict) -> str:
    """POSIX sh hook generated from the policy (Git for Windows runs hooks through its bundled sh)."""
    lines = ["#!/bin/sh", "# generated from POLICY by cloud360 git_dr; do not edit by hand", f"zero={ZERO}", "rc=0",
             "while read old new ref; do", '  case "$ref" in']
    for branch, rules in policy["protected_branches"].items():
        lines.append(f"    refs/heads/{branch})")
        if not rules["allow_deletions"]:
            lines.append(f'      if [ "$new" = "$zero" ]; then echo "policy: deleting {branch} is not allowed" >&2; rc=1; fi')
        if not rules["allow_force_pushes"]:
            lines.append(f'      if [ "$old" != "$zero" ] && [ "$new" != "$zero" ] && ! git merge-base --is-ancestor "$old" "$new"; then '
                         f'echo "policy: non-fast-forward (force) push to {branch} is not allowed" >&2; rc=1; fi')
        lines.append("      ;;")
    for pattern in policy["protected_tags"]:
        lines += [f"    refs/tags/{pattern})",
                  '      if [ "$old" != "$zero" ]; then echo "policy: protected tag $ref cannot be moved or deleted" >&2; rc=1; fi',
                  "      ;;"]
    lines += ["  esac", "done", "exit $rc", ""]
    return "\n".join(lines)


def github_payload(policy: dict) -> dict:
    """Equivalent body for PUT /repos/{owner}/{repo}/branches/{branch}/protection (written only, never sent)."""
    return {b: {"required_status_checks": None, "enforce_admins": True,
                "required_pull_request_reviews": {"required_approving_review_count": r["required_approving_review_count"]},
                "restrictions": None, "allow_force_pushes": r["allow_force_pushes"], "allow_deletions": r["allow_deletions"],
                "required_linear_history": r["required_linear_history"]} for b, r in policy["protected_branches"].items()}


def run(root: Path | None = None, keep: bool = False) -> dict:
    base = Path(root) if root else Path(tempfile.mkdtemp(prefix="cloud360-git-dr-"))
    sb = Sandbox(base / "lab")
    origin, alice, bob = sb.root / "origin.git", sb.root / "alice", sb.root / "bob"
    r: dict = {"sandbox": str(sb.root), "incidents": {}}
    try:
        sb.git(sb.root, "init", "-q", "--bare", "-b", "main", str(origin))
        sb.git(origin, "config", "core.logAllRefUpdates", "true")  # bare repos keep no reflog by default
        for who, path in (("Alice", alice), ("Bob", bob)):
            sb.git(sb.root, "clone", "-q", str(origin), str(path))
            sb.check_remote(path)
            sb.git(path, "config", "user.name", who)
            sb.git(path, "config", "user.email", f"{who.lower()}@lab.invalid")
        sb.commit(alice, "pipeline/medallion.py", "bronze -> silver -> gold\n", "feat: medallion skeleton")
        sb.commit(alice, "pipeline/quality.py", "checks = ['not_null']\n", "feat: quality checks")
        sb.git(alice, "push", "-q", "origin", "main")
        sb.git(alice, "tag", "-a", "v1.0", "-m", "release 1.0")
        sb.git(alice, "push", "-q", "origin", "v1.0")
        sb.git(bob, "pull", "-q", "--ff-only")

        # 1) force push overwrites a teammate's commit; recover from the bare origin's reflog
        lost = sb.commit(alice, "pipeline/gold.py", "point_in_time = True\n", "feat: point-in-time gold")
        sb.git(alice, "push", "-q", "origin", "main")
        sb.commit(bob, "README.md", "lab\n", "docs: readme (on a stale main)")
        bob_push = sb.git(bob, "push", "origin", "main", check=False)  # rejected: non-fast-forward
        sb.git(bob, "push", "-q", "--force", "origin", "main")       # the incident (sandbox only)
        lost_reachable_after = sb.git(origin, "merge-base", "--is-ancestor", lost, "main", check=False).returncode == 0
        reflog = sb.git(origin, "reflog", "show", "--format=%H", "refs/heads/main").stdout.split()
        sb.git(bob, "fetch", "-q", "origin", f"{reflog[1]}:refs/heads/rescue/gold")  # the overwritten tip, from the reflog
        sb.git(bob, "merge", "-q", "--no-edit", "rescue/gold")
        sb.git(bob, "push", "-q", "origin", "main")
        r["incidents"]["force_push_overwrite"] = {
            "plain_push_rejected": bob_push.returncode != 0, "commit_lost_after_force": not lost_reachable_after,
            "recovered_from": "origin reflog main@{1}", "recovered": sb.git(origin, "merge-base", "--is-ancestor", lost, "main", check=False).returncode == 0}

        # 2) --force-with-lease refuses to overwrite work it has not seen
        sb.git(alice, "fetch", "-q")
        sb.commit(bob, "pipeline/streaming.py", "watermark = '10 minutes'\n", "feat: streaming")
        sb.git(bob, "push", "-q", "origin", "main")
        sb.git(alice, "reset", "-q", "--hard", "origin/main")  # alice's view is now stale (does not have streaming)
        sb.git(alice, "commit", "-q", "--allow-empty", "-m", "chore: rewrite attempt")
        lease = sb.git(alice, "push", "--force-with-lease=main:origin/main", "origin", "main", check=False)
        r["incidents"]["force_with_lease"] = {"rejected": lease.returncode != 0, "reason_stale_info": "stale info" in lease.stderr,
                                              "origin_kept_streaming": sb.git(origin, "cat-file", "-e", "main:pipeline/streaming.py", check=False).returncode == 0}
        sb.git(alice, "fetch", "-q")
        sb.git(alice, "reset", "-q", "--hard", "origin/main")

        # 3) accidental reset --hard of unpushed local commits; recover with the local reflog
        local = sb.commit(alice, "pipeline/cdc.py", "merge on seq\n", "feat: cdc merge (unpushed)")
        sb.git(alice, "reset", "-q", "--hard", "HEAD~1")
        gone = sb.git(alice, "cat-file", "-e", "HEAD:pipeline/cdc.py", check=False).returncode != 0
        sb.git(alice, "reset", "-q", "--hard", "HEAD@{1}")
        r["incidents"]["reset_hard"] = {"file_gone_after_reset": gone, "recovered_via": "HEAD@{1}", "recovered": sb.sha(alice, "HEAD") == local}
        sb.git(alice, "push", "-q", "origin", "main")

        # 4) feature branch deleted with -D before merge; recover from the reflog
        sb.git(alice, "switch", "-q", "-c", "feature/drift")
        drift = sb.commit(alice, "monitoring/psi.py", "bins = 'fixed'\n", "feat: psi with fixed bins")
        sb.git(alice, "switch", "-q", "main")
        sb.git(alice, "branch", "-q", "-D", "feature/drift")
        hit = [l.split()[0] for l in sb.git(alice, "reflog", "--format=%H %gs").stdout.splitlines() if "psi with fixed bins" in l]
        sb.git(alice, "branch", "feature/drift", hit[0])
        r["incidents"]["deleted_branch"] = {"recovered": sb.sha(alice, "feature/drift") == drift, "found_in": "HEAD reflog"}

        # 5) bad commit already on shared main -> revert (history preserved, no rewrite)
        sb.git(bob, "pull", "-q", "--ff-only")
        before = int(sb.git(bob, "rev-list", "--count", "HEAD").stdout)
        bad = sb.commit(bob, "pipeline/quality.py", "checks = []\n", "fix: disable checks (bad)")
        sb.git(bob, "push", "-q", "origin", "main")
        sb.git(bob, "revert", "--no-edit", bad)
        sb.git(bob, "push", "-q", "origin", "main")
        r["incidents"]["revert"] = {"content_restored": (bob / "pipeline/quality.py").read_text() == "checks = ['not_null']\n",
                                    "history_grew_by_2": int(sb.git(bob, "rev-list", "--count", "HEAD").stdout) == before + 2}

        # 6) hotfix cherry-picked to a release branch
        sb.git(bob, "switch", "-q", "-c", "release/1.x", "v1.0")
        sb.git(bob, "switch", "-q", "main")
        hotfix_main = sb.commit(bob, "pipeline/medallion.py", "bronze -> silver -> gold\n# fix: timezone BRT\n", "fix: timezone BRT")
        sb.git(bob, "switch", "-q", "release/1.x")
        sb.git(bob, "cherry-pick", "-x", hotfix_main)
        msg = sb.git(bob, "log", "-1", "--format=%B").stdout
        r["incidents"]["cherry_pick"] = {"applied": "timezone BRT" in (bob / "pipeline/medallion.py").read_text(),
                                         "traceable": f"cherry picked from commit {hotfix_main}" in msg,
                                         "release_without_later_features": not (bob / "pipeline/streaming.py").exists()}
        sb.git(bob, "switch", "-q", "main")
        sb.git(bob, "push", "-q", "origin", "main", "release/1.x")

        # 7) rebase conflict: detect, abort safely, then resolve
        sb.git(alice, "fetch", "-q")
        sb.git(alice, "switch", "-q", "feature/drift")
        sb.commit(alice, "pipeline/medallion.py", "bronze -> silver -> gold\n# drift hook\n", "feat: drift hook in medallion")
        tip = sb.sha(alice, "HEAD")
        rb = sb.git(alice, "rebase", "origin/main", check=False)
        conflicted = sb.git(alice, "diff", "--name-only", "--diff-filter=U").stdout.split()
        sb.git(alice, "rebase", "--abort")
        aborted_clean = sb.sha(alice, "HEAD") == tip and not sb.git(alice, "status", "--porcelain").stdout.strip()
        sb.git(alice, "rebase", "origin/main", check=False)
        (alice / "pipeline/medallion.py").write_text("bronze -> silver -> gold\n# fix: timezone BRT\n# drift hook\n", encoding="utf-8")
        sb.git(alice, "add", "pipeline/medallion.py")
        sb.git(alice, "-c", "core.editor=true", "rebase", "--continue")
        r["incidents"]["rebase_conflict"] = {"conflict_detected": rb.returncode != 0 and conflicted == ["pipeline/medallion.py"],
                                             "abort_restored_tip": aborted_clean,
                                             "resolved_linear": sb.git(alice, "merge-base", "--is-ancestor", "origin/main", "HEAD", check=False).returncode == 0}
        sb.git(alice, "switch", "-q", "main")

        # 8) release tag deleted on origin; restored from a clone (same tag object)
        tag_obj = sb.sha(alice, "refs/tags/v1.0")
        sb.git(bob, "push", "-q", "origin", ":refs/tags/v1.0")
        missing = sb.git(origin, "rev-parse", "-q", "--verify", "refs/tags/v1.0", check=False).returncode != 0
        sb.git(alice, "push", "-q", "origin", "refs/tags/v1.0")
        r["incidents"]["deleted_tag"] = {"missing_on_origin": missing, "restored_same_object": sb.sha(origin, "refs/tags/v1.0") == tag_obj,
                                         "annotated": sb.git(origin, "cat-file", "-t", "v1.0").stdout.strip() == "tag"}

        # 9) worktree: hotfix in parallel without stashing the current work
        (alice / "wip.txt").write_text("uncommitted work in progress\n", encoding="utf-8")
        wt = sb.root / "alice-hotfix"
        sb.git(alice, "worktree", "add", "-q", "-b", "hotfix/null-income", str(wt), "origin/main")
        sb.git(wt, "config", "user.name", "Alice")
        sb.commit(wt, "pipeline/quality.py", "checks = ['not_null', 'income_positive']\n", "fix: income must be positive")
        listed = sb.git(alice, "worktree", "list", "--porcelain").stdout.count("worktree ")
        sb.git(alice, "worktree", "remove", str(wt))
        r["incidents"]["worktree"] = {"two_worktrees_listed": listed == 2, "wip_untouched": (alice / "wip.txt").exists(),
                                      "branch_kept_after_remove": sb.git(alice, "rev-parse", "-q", "--verify", "hotfix/null-income", check=False).returncode == 0}
        (alice / "wip.txt").unlink()

        # 10) origin destroyed; restored from a verified bundle
        bundle = sb.root / "origin-backup.bundle"
        sb.git(origin, "bundle", "create", str(bundle), "--all")
        verify = sb.git(origin, "bundle", "verify", str(bundle), check=False)
        refs_before = sb.git(origin, "show-ref").stdout
        _force_rmtree(origin)
        sb.git(sb.root, "clone", "-q", "--mirror", str(bundle), str(origin))
        sb.git(origin, "remote", "remove", "origin")
        sb.git(origin, "config", "core.logAllRefUpdates", "true")
        r["incidents"]["bundle_restore"] = {"bundle_verified": verify.returncode == 0, "refs_identical": sb.git(origin, "show-ref").stdout == refs_before,
                                            "fsck_clean": sb.git(origin, "fsck", "--no-progress", check=False).returncode == 0}

        # 11) branch protection as code, enforced by a pre-receive hook generated from POLICY
        hook = origin / "hooks" / "pre-receive"
        hook.write_text(pre_receive_hook(POLICY), encoding="utf-8", newline="\n")
        hook.chmod(0o755)
        sb.git(bob, "fetch", "-q")
        sb.git(bob, "reset", "-q", "--hard", "origin/main")
        sb.git(bob, "commit", "-q", "--amend", "-m", "rewrite main (should be blocked)")
        forced = sb.git(bob, "push", "--force", "origin", "main", check=False)
        deleted = sb.git(bob, "push", "origin", ":main", check=False)
        moved_tag = sb.git(bob, "push", "--force", "origin", "HEAD:refs/tags/v1.0", check=False)
        sb.git(bob, "reset", "-q", "--hard", "origin/main")
        sb.git(bob, "switch", "-q", "-c", "feature/ok")
        sb.commit(bob, "docs/runbook.md", "restore from bundle\n", "docs: runbook")
        allowed = sb.git(bob, "push", "-q", "origin", "feature/ok", check=False)
        r["incidents"]["branch_protection"] = {
            "force_push_main_blocked": forced.returncode != 0 and "non-fast-forward (force) push to main" in forced.stderr,
            "delete_main_blocked": deleted.returncode != 0 and "deleting main" in deleted.stderr,
            "move_release_tag_blocked": moved_tag.returncode != 0 and "protected tag" in moved_tag.stderr,
            "feature_push_allowed": allowed.returncode == 0,
            "github_payload_written_not_sent": github_payload(POLICY)}

        checks = {f"{name}.{k}": v for name, inc in r["incidents"].items() for k, v in inc.items() if isinstance(v, bool)}
        r["checks"] = checks
        r["ok"] = all(checks.values())
        r["git_version"] = sb.git(sb.root, "--version").stdout.strip()
        r["commands_run"] = len(sb.log)
        r["destructive_commands_sandboxed"] = sorted({c["cmd"].split()[0] + " " + c["cmd"].split()[1] for c in sb.log
                                                      if any(x in c["cmd"] for x in ("--force", "reset -q --hard", "branch -q -D", ":refs/tags", ":main"))})
        return r
    finally:
        if not keep:
            _force_rmtree(base)
