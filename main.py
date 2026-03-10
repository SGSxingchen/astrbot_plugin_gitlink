"""
AstrBot Plugin: GitLink
Link Git repositories and GitHub accounts.
Provides LLM tools for cloning, browsing, reading, searching repos,
and querying GitHub API with token authentication.
"""

import shutil
from pathlib import Path

import aiohttp

from astrbot.api import AstrBotConfig
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register
from astrbot.core.utils.astrbot_path import get_astrbot_data_path

from .core.git_utils import (
    inject_token_to_url,
    run_git,
    safe_path,
    sanitize_output,
    truncate,
)

REPOS_DIR = (
    Path(get_astrbot_data_path()) / "plugin_data" / "astrbot_plugin_gitlink" / "repos"
)

GITHUB_API = "https://api.github.com"


@register(
    "astrbot_plugin_gitlink",
    "Xia",
    "链接Git仓库与GitHub账户的工具集，支持Token认证、克隆、浏览、搜索、提交历史等操作",
    "1.2.0",
    "",
)
class AstrbotPluginGitlink(Star):
    def __init__(self, context: Context, config: AstrBotConfig = None):
        super().__init__(context)
        self.config = config or {}
        self.repos_dir = REPOS_DIR
        self.repos_dir.mkdir(parents=True, exist_ok=True)

    @property
    def github_token(self) -> str:
        return self.config.get("github_token", "")

    @property
    def github_username(self) -> str:
        return self.config.get("github_username", "")

    def _get_auth_headers(self) -> dict:
        headers = {"Accept": "application/vnd.github.v3+json"}
        if self.github_token:
            headers["Authorization"] = f"Bearer {self.github_token}"
        return headers

    def _get_repo_path(self, repo_name: str) -> Path:
        return self.repos_dir / repo_name

    async def terminate(self):
        pass

    # ─── Git Local Tools ────────────────────────────────────────────

    @filter.llm_tool(name="git_clone")
    async def git_clone(
        self, event: AstrMessageEvent, repo_url: str, repo_name: str = ""
    ) -> str:
        """Clone a git repository to local storage for browsing and analysis. Automatically uses GitHub token if configured.

        Args:
            repo_url(string): The git repository URL to clone (e.g. https://github.com/user/repo.git)
            repo_name(string): Optional custom name for the local repo directory. If empty, auto-derived from URL.
        """
        if not repo_name:
            repo_name = repo_url.rstrip("/").split("/")[-1]
            if repo_name.endswith(".git"):
                repo_name = repo_name[:-4]

        repo_path = self._get_repo_path(repo_name)
        if repo_path.exists():
            return f"Repository '{repo_name}' already exists locally. Use git_pull to update it, or git_delete_repo to remove it first."

        auth_url = inject_token_to_url(repo_url, self.github_token)
        stdout, stderr, rc = await run_git(
            "clone", "--depth", "1", auth_url, str(repo_path), timeout=300
        )
        if rc != 0:
            return (
                f"Clone failed:\n{sanitize_output(stderr.strip(), self.github_token)}"
            )
        else:
            await run_git("remote", "set-url", "origin", repo_url, cwd=str(repo_path))
            return f"Successfully cloned '{repo_name}' from {repo_url}"

    @filter.llm_tool(name="git_clone_full")
    async def git_clone_full(
        self, event: AstrMessageEvent, repo_url: str, repo_name: str = ""
    ) -> str:
        """Clone a git repository with FULL history (not shallow). Use this when you need complete commit history.

        Args:
            repo_url(string): The git repository URL to clone
            repo_name(string): Optional custom name for the local repo directory.
        """
        if not repo_name:
            repo_name = repo_url.rstrip("/").split("/")[-1]
            if repo_name.endswith(".git"):
                repo_name = repo_name[:-4]

        repo_path = self._get_repo_path(repo_name)
        if repo_path.exists():
            return f"Repository '{repo_name}' already exists locally. Use git_pull to update it, or git_delete_repo to remove it first."

        auth_url = inject_token_to_url(repo_url, self.github_token)
        stdout, stderr, rc = await run_git(
            "clone", auth_url, str(repo_path), timeout=600
        )
        if rc != 0:
            return (
                f"Clone failed:\n{sanitize_output(stderr.strip(), self.github_token)}"
            )
        else:
            await run_git("remote", "set-url", "origin", repo_url, cwd=str(repo_path))
            return f"Successfully cloned '{repo_name}' (full history) from {repo_url}"

    @filter.llm_tool(name="git_list_local_repos")
    async def git_list_local_repos(self, event: AstrMessageEvent) -> str:
        """List all locally cloned git repositories.

        Args:
        """
        if not self.repos_dir.exists():
            return "No repositories cloned yet."

        repos = []
        for d in sorted(self.repos_dir.iterdir()):
            if d.is_dir() and (d / ".git").exists():
                stdout, _, rc = await run_git("remote", "get-url", "origin", cwd=str(d))
                url = stdout.strip() if rc == 0 else "unknown"
                stdout2, _, rc2 = await run_git("branch", "--show-current", cwd=str(d))
                branch = stdout2.strip() if rc2 == 0 else "unknown"
                repos.append(f"- {d.name}  (branch: {branch}, remote: {url})")

        if not repos:
            return "No repositories cloned yet."
        return "Local repositories:\n" + "\n".join(repos)

    @filter.llm_tool(name="git_browse")
    async def git_browse(
        self, event: AstrMessageEvent, repo_name: str, path: str = ""
    ) -> str:
        """Browse directory structure of a cloned repository. Shows files and folders at the given path.

        Args:
            repo_name(string): Name of the local repository
            path(string): Relative path within the repo to browse. Empty string for root.
        """
        repo_path = self._get_repo_path(repo_name)
        if not repo_path.exists():
            return f"Repository '{repo_name}' not found. Use git_list_local_repos to see available repos."

        try:
            target = safe_path(repo_path, path) if path else repo_path
        except ValueError:
            return "Invalid path."

        if not target.exists():
            return f"Path '{path}' does not exist in '{repo_name}'."

        if target.is_file():
            return f"'{path}' is a file (size: {target.stat().st_size} bytes). Use git_read_file to read it."

        entries = []
        for item in sorted(target.iterdir()):
            if item.name == ".git":
                continue
            prefix = "[DIR] " if item.is_dir() else "      "
            size_info = "" if item.is_dir() else f"  ({item.stat().st_size} bytes)"
            entries.append(f"{prefix}{item.name}{size_info}")

        if not entries:
            return f"Directory '{path or '/'}' is empty."

        display_path = path or "/"
        result = f"Contents of {repo_name}/{display_path}:\n" + "\n".join(entries[:100])
        if len(entries) > 100:
            result += f"\n... and {len(entries) - 100} more items"
        return result

    @filter.llm_tool(name="git_read_file")
    async def git_read_file(
        self, event: AstrMessageEvent, repo_name: str, path: str, max_lines: str = "200"
    ) -> str:
        """Read a file from a cloned repository.

        Args:
            repo_name(string): Name of the local repository
            path(string): Relative file path within the repo
            max_lines(string): Maximum number of lines to read, default 200. Use 'all' for full file.
        """
        repo_path = self._get_repo_path(repo_name)
        if not repo_path.exists():
            return f"Repository '{repo_name}' not found."

        try:
            target = safe_path(repo_path, path)
        except ValueError:
            return "Invalid path."

        if not target.exists():
            return f"File '{path}' does not exist."

        if target.is_dir():
            return f"'{path}' is a directory. Use git_browse instead."

        size = target.stat().st_size
        if size > 500_000:
            return f"File is too large ({size} bytes). Consider reading a specific section."

        try:
            content = target.read_text(errors="replace")
        except Exception as e:
            return f"Error reading file: {e}"

        lines = content.split("\n")
        if max_lines.lower() != "all":
            try:
                limit = int(max_lines)
            except ValueError:
                limit = 200
            if len(lines) > limit:
                content = "\n".join(lines[:limit])
                content += f"\n\n... ({len(lines)} lines total, showing first {limit})"

        return f"File: {repo_name}/{path} ({len(lines)} lines, {size} bytes)\n---\n{truncate(content, 4000)}"

    @filter.llm_tool(name="git_log")
    async def git_log(
        self,
        event: AstrMessageEvent,
        repo_name: str,
        count: str = "10",
        file_path: str = "",
    ) -> str:
        """View git commit history of a repository.

        Args:
            repo_name(string): Name of the local repository
            count(string): Number of commits to show (default 10)
            file_path(string): Optional file path to show history for a specific file
        """
        repo_path = self._get_repo_path(repo_name)
        if not repo_path.exists():
            return f"Repository '{repo_name}' not found."

        try:
            n = int(count)
        except ValueError:
            n = 10

        args = ["log", f"-{n}", "--oneline", "--no-decorate"]
        if file_path:
            args += ["--", file_path]

        stdout, stderr, rc = await run_git(*args, cwd=str(repo_path))
        if rc != 0:
            return f"Error: {stderr.strip()}"
        elif not stdout.strip():
            return "No commits found."
        return f"Commit log for {repo_name}:\n{truncate(stdout.strip(), 3000)}"

    @filter.llm_tool(name="git_log_detail")
    async def git_log_detail(
        self, event: AstrMessageEvent, repo_name: str, commit_hash: str
    ) -> str:
        """View detailed info about a specific commit including changed files.

        Args:
            repo_name(string): Name of the local repository
            commit_hash(string): The commit hash (short or full) to inspect
        """
        repo_path = self._get_repo_path(repo_name)
        if not repo_path.exists():
            return f"Repository '{repo_name}' not found."

        stdout, stderr, rc = await run_git(
            "show",
            "--stat",
            "--format=Commit: %H%nAuthor: %an <%ae>%nDate: %ai%nMessage: %s%n",
            commit_hash,
            cwd=str(repo_path),
        )
        if rc != 0:
            return f"Error: {stderr.strip()}"
        return truncate(stdout.strip(), 3000)

    @filter.llm_tool(name="git_pull")
    async def git_pull(self, event: AstrMessageEvent, repo_name: str) -> str:
        """Pull latest changes for a cloned repository. Uses GitHub token for authentication if configured.

        Args:
            repo_name(string): Name of the local repository to update
        """
        repo_path = self._get_repo_path(repo_name)
        if not repo_path.exists():
            return f"Repository '{repo_name}' not found."

        original_url = None
        if self.github_token:
            stdout_url, _, _ = await run_git(
                "remote", "get-url", "origin", cwd=str(repo_path)
            )
            original_url = stdout_url.strip()
            auth_url = inject_token_to_url(original_url, self.github_token)
            await run_git("remote", "set-url", "origin", auth_url, cwd=str(repo_path))

        stdout, stderr, rc = await run_git("pull", cwd=str(repo_path), timeout=120)

        if original_url:
            await run_git(
                "remote", "set-url", "origin", original_url, cwd=str(repo_path)
            )

        if rc != 0:
            return f"Pull failed:\n{sanitize_output(stderr.strip(), self.github_token)}"
        output = stdout.strip() or stderr.strip() or "Pull completed."
        return f"Pull result for '{repo_name}':\n{sanitize_output(output, self.github_token)}"

    @filter.llm_tool(name="git_diff")
    async def git_diff(
        self, event: AstrMessageEvent, repo_name: str, target: str = "HEAD~1"
    ) -> str:
        """View diff / changes in a repository. Can compare with a previous commit.

        Args:
            repo_name(string): Name of the local repository
            target(string): Diff target, e.g. 'HEAD~1' (default), a commit hash, or 'staged' for staged changes.
        """
        repo_path = self._get_repo_path(repo_name)
        if not repo_path.exists():
            return f"Repository '{repo_name}' not found."

        if target == "staged":
            args = ["diff", "--cached", "--stat"]
        else:
            args = ["diff", target, "--stat"]

        stdout, stderr, rc = await run_git(*args, cwd=str(repo_path))
        if rc != 0:
            return f"Error: {stderr.strip()}"
        elif not stdout.strip():
            return "No differences found."
        return f"Diff summary for '{repo_name}' vs {target}:\n{truncate(stdout.strip(), 3000)}"

    @filter.llm_tool(name="git_search")
    async def git_search(
        self,
        event: AstrMessageEvent,
        repo_name: str,
        keyword: str,
        file_pattern: str = "",
    ) -> str:
        """Search for a keyword in repository files using git grep.

        Args:
            repo_name(string): Name of the local repository
            keyword(string): The keyword or pattern to search for
            file_pattern(string): Optional file glob pattern to limit search (e.g. '*.py', 'src/*.js')
        """
        repo_path = self._get_repo_path(repo_name)
        if not repo_path.exists():
            return f"Repository '{repo_name}' not found."

        args = ["grep", "-n", "-I", "--max-count=5", keyword]
        if file_pattern:
            args += ["--", file_pattern]

        stdout, stderr, rc = await run_git(*args, cwd=str(repo_path))
        if rc == 1:
            return f"No matches found for '{keyword}' in '{repo_name}'."
        elif rc != 0:
            return f"Error: {stderr.strip()}"
        return f"Search results for '{keyword}' in {repo_name}:\n{truncate(stdout.strip(), 3000)}"

    @filter.llm_tool(name="git_branches")
    async def git_branches(self, event: AstrMessageEvent, repo_name: str) -> str:
        """List all branches of a cloned repository.

        Args:
            repo_name(string): Name of the local repository
        """
        repo_path = self._get_repo_path(repo_name)
        if not repo_path.exists():
            return f"Repository '{repo_name}' not found."

        stdout, stderr, rc = await run_git("branch", "-a", cwd=str(repo_path))
        if rc != 0:
            return f"Error: {stderr.strip()}"
        return f"Branches of '{repo_name}':\n{stdout.strip()}"

    @filter.llm_tool(name="git_checkout")
    async def git_checkout(
        self, event: AstrMessageEvent, repo_name: str, branch: str
    ) -> str:
        """Switch to a different branch or tag in a cloned repository.

        Args:
            repo_name(string): Name of the local repository
            branch(string): Branch name or tag to checkout
        """
        repo_path = self._get_repo_path(repo_name)
        if not repo_path.exists():
            return f"Repository '{repo_name}' not found."

        stdout, stderr, rc = await run_git("checkout", branch, cwd=str(repo_path))
        if rc != 0:
            original_url = None
            if self.github_token:
                stdout_url, _, _ = await run_git(
                    "remote", "get-url", "origin", cwd=str(repo_path)
                )
                original_url = stdout_url.strip()
                auth_url = inject_token_to_url(original_url, self.github_token)
                await run_git(
                    "remote", "set-url", "origin", auth_url, cwd=str(repo_path)
                )

            await run_git("fetch", "--all", cwd=str(repo_path))

            if original_url:
                await run_git(
                    "remote", "set-url", "origin", original_url, cwd=str(repo_path)
                )

            stdout, stderr, rc = await run_git("checkout", branch, cwd=str(repo_path))
            if rc != 0:
                return f"Checkout failed:\n{sanitize_output(stderr.strip(), self.github_token)}"

        output = stderr.strip() or stdout.strip() or f"Switched to '{branch}'"
        return sanitize_output(output, self.github_token)

    @filter.llm_tool(name="git_delete_repo")
    async def git_delete_repo(self, event: AstrMessageEvent, repo_name: str) -> str:
        """Delete a locally cloned repository to free up space.

        Args:
            repo_name(string): Name of the local repository to delete
        """
        repo_path = self._get_repo_path(repo_name)
        if not repo_path.exists():
            return f"Repository '{repo_name}' not found."

        try:
            shutil.rmtree(repo_path)
            return f"Repository '{repo_name}' has been deleted."
        except Exception as e:
            return f"Error deleting repository: {e}"

    # ─── Git Write Tools ────────────────────────────────────────────

    @filter.llm_tool(name="git_init_repo")
    async def git_init_repo(
        self, event: AstrMessageEvent, repo_name: str, default_branch: str = "main"
    ) -> str:
        """Initialize a new empty git repository locally. Use this to create a brand new repo before adding files.

        Args:
            repo_name(string): Name for the new local repository directory.
            default_branch(string): Default branch name, defaults to 'main'.
        """
        repo_path = self._get_repo_path(repo_name)
        if repo_path.exists():
            return f"Directory '{repo_name}' already exists. Use a different name or delete it first."

        repo_path.mkdir(parents=True, exist_ok=True)
        stdout, stderr, rc = await run_git(
            "init", "-b", default_branch, cwd=str(repo_path)
        )
        if rc != 0:
            return f"Init failed:\n{stderr.strip()}"

        # Configure git user for this repo
        await run_git(
            "config", "user.name", self.github_username or "AstrBot", cwd=str(repo_path)
        )
        await run_git(
            "config",
            "user.email",
            f"{self.github_username or 'astrbot'}@users.noreply.github.com",
            cwd=str(repo_path),
        )

        return f"Initialized empty repository '{repo_name}' with branch '{default_branch}'."

    @filter.llm_tool(name="git_add")
    async def git_add(
        self, event: AstrMessageEvent, repo_name: str, paths: str = "."
    ) -> str:
        """Stage files for commit in a local repository. Equivalent to 'git add'.

        Args:
            repo_name(string): Name of the local repository.
            paths(string): File paths to stage, space-separated. Use '.' to stage all changes.
        """
        repo_path = self._get_repo_path(repo_name)
        if not repo_path.exists():
            return f"Repository '{repo_name}' not found."

        args = ["add"] + paths.split()
        stdout, stderr, rc = await run_git(*args, cwd=str(repo_path))
        if rc != 0:
            return f"git add failed:\n{stderr.strip()}"

        # Show what was staged
        status_out, _, _ = await run_git("status", "--short", cwd=str(repo_path))
        return f"Staged files in '{repo_name}':\n{truncate(status_out.strip(), 2000) if status_out.strip() else '(no changes)'}"

    @filter.llm_tool(name="git_commit")
    async def git_commit(
        self, event: AstrMessageEvent, repo_name: str, message: str
    ) -> str:
        """Create a commit with staged changes in a local repository.

        Args:
            repo_name(string): Name of the local repository.
            message(string): Commit message.
        """
        repo_path = self._get_repo_path(repo_name)
        if not repo_path.exists():
            return f"Repository '{repo_name}' not found."

        stdout, stderr, rc = await run_git("commit", "-m", message, cwd=str(repo_path))
        if rc != 0:
            err = stderr.strip() or stdout.strip()
            return f"Commit failed:\n{err}"

        # Get the commit hash
        hash_out, _, _ = await run_git(
            "rev-parse", "--short", "HEAD", cwd=str(repo_path)
        )
        return f"Committed in '{repo_name}': [{hash_out.strip()}] {message}"

    @filter.llm_tool(name="git_add_remote")
    async def git_add_remote(
        self,
        event: AstrMessageEvent,
        repo_name: str,
        remote_url: str,
        remote_name: str = "origin",
    ) -> str:
        """Add or update a remote URL for a local repository.

        Args:
            repo_name(string): Name of the local repository.
            remote_url(string): The remote repository URL (e.g. https://github.com/user/repo.git).
            remote_name(string): Remote name, defaults to 'origin'.
        """
        repo_path = self._get_repo_path(repo_name)
        if not repo_path.exists():
            return f"Repository '{repo_name}' not found."

        # Check if remote already exists
        stdout, _, rc = await run_git(
            "remote", "get-url", remote_name, cwd=str(repo_path)
        )
        if rc == 0:
            # Remote exists, update it
            await run_git(
                "remote", "set-url", remote_name, remote_url, cwd=str(repo_path)
            )
            return f"Updated remote '{remote_name}' to {remote_url} in '{repo_name}'."
        else:
            # Add new remote
            _, stderr, rc = await run_git(
                "remote", "add", remote_name, remote_url, cwd=str(repo_path)
            )
            if rc != 0:
                return f"Failed to add remote:\n{stderr.strip()}"
            return f"Added remote '{remote_name}' -> {remote_url} in '{repo_name}'."

    @filter.llm_tool(name="git_push")
    async def git_push(
        self,
        event: AstrMessageEvent,
        repo_name: str,
        remote: str = "origin",
        branch: str = "",
        force: str = "false",
    ) -> str:
        """Push local commits to a remote repository. Uses GitHub token for authentication if configured.

        Args:
            repo_name(string): Name of the local repository.
            remote(string): Remote name, defaults to 'origin'.
            branch(string): Branch to push. If empty, pushes current branch.
            force(string): Set to 'true' to force push. Defaults to 'false'.
        """
        repo_path = self._get_repo_path(repo_name)
        if not repo_path.exists():
            return f"Repository '{repo_name}' not found."

        # Get current branch if not specified
        if not branch:
            stdout_b, _, _ = await run_git(
                "branch", "--show-current", cwd=str(repo_path)
            )
            branch = stdout_b.strip() or "main"

        # Inject token for auth
        original_url = None
        if self.github_token:
            stdout_url, _, rc = await run_git(
                "remote", "get-url", remote, cwd=str(repo_path)
            )
            if rc == 0:
                original_url = stdout_url.strip()
                auth_url = inject_token_to_url(original_url, self.github_token)
                await run_git("remote", "set-url", remote, auth_url, cwd=str(repo_path))

        args = ["push", "-u", remote, branch]
        if force.lower() == "true":
            args.insert(1, "--force")

        stdout, stderr, rc = await run_git(*args, cwd=str(repo_path), timeout=120)

        # Restore original URL (without token)
        if original_url:
            await run_git("remote", "set-url", remote, original_url, cwd=str(repo_path))

        if rc != 0:
            return f"Push failed:\n{sanitize_output(stderr.strip(), self.github_token)}"
        output = stderr.strip() or stdout.strip() or "Push completed."
        return f"Push result for '{repo_name}':\n{sanitize_output(output, self.github_token)}"

    @filter.llm_tool(name="git_status")
    async def git_status(self, event: AstrMessageEvent, repo_name: str) -> str:
        """Show the working tree status of a local repository (staged, modified, untracked files).

        Args:
            repo_name(string): Name of the local repository.
        """
        repo_path = self._get_repo_path(repo_name)
        if not repo_path.exists():
            return f"Repository '{repo_name}' not found."

        stdout, stderr, rc = await run_git("status", "--short", cwd=str(repo_path))
        if rc != 0:
            return f"Error: {stderr.strip()}"
        if not stdout.strip():
            return f"Working tree of '{repo_name}' is clean."
        return f"Status of '{repo_name}':\n{truncate(stdout.strip(), 3000)}"

    # ─── GitHub API Tools ───────────────────────────────────────────

    @filter.llm_tool(name="github_whoami")
    async def github_whoami(self, event: AstrMessageEvent) -> str:
        """Check the currently linked GitHub account info. Shows username, bio, public repos count, etc.

        Args:
        """
        if not self.github_token:
            return "No GitHub token configured. Please set it in plugin config."

        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"{GITHUB_API}/user", headers=self._get_auth_headers()
            ) as resp:
                if resp.status != 200:
                    body = await resp.text()
                    return f"GitHub API error ({resp.status}): {body[:500]}"
                data = await resp.json()

        lines = [
            f"Login: {data.get('login', 'N/A')}",
            f"Name: {data.get('name', 'N/A')}",
            f"Bio: {data.get('bio', 'N/A')}",
            f"Public repos: {data.get('public_repos', 0)}",
            f"Followers: {data.get('followers', 0)}",
            f"Following: {data.get('following', 0)}",
            f"URL: {data.get('html_url', 'N/A')}",
        ]
        return "GitHub account info:\n" + "\n".join(lines)

    @filter.llm_tool(name="github_list_repos")
    async def github_list_repos(
        self, event: AstrMessageEvent, user: str = "", page: str = "1"
    ) -> str:
        """List GitHub repositories for the linked account or a specified user. Shows repo name, description, stars, and visibility.

        Args:
            user(string): GitHub username to list repos for. Leave empty to list your own repos.
            page(string): Page number for pagination, default 1. Each page shows 30 repos.
        """
        try:
            p = int(page)
        except ValueError:
            p = 1

        if user:
            url = f"{GITHUB_API}/users/{user}/repos?per_page=30&page={p}&sort=updated"
        else:
            if not self.github_token:
                return "No GitHub token configured. Provide a username or set token in config."
            url = f"{GITHUB_API}/user/repos?per_page=30&page={p}&sort=updated&affiliation=owner"

        async with aiohttp.ClientSession() as session:
            async with session.get(url, headers=self._get_auth_headers()) as resp:
                if resp.status != 200:
                    body = await resp.text()
                    return f"GitHub API error ({resp.status}): {body[:500]}"
                repos = await resp.json()

        if not repos:
            return "No repositories found."

        lines = []
        for r in repos:
            visibility = "private" if r.get("private") else "public"
            stars = r.get("stargazers_count", 0)
            desc = r.get("description") or ""
            if len(desc) > 60:
                desc = desc[:60] + "..."
            lines.append(f"- {r['full_name']} [{visibility}] \u2605{stars}\n  {desc}")

        return f"Repositories (page {p}):\n" + "\n".join(lines)

    @filter.llm_tool(name="github_repo_info")
    async def github_repo_info(self, event: AstrMessageEvent, repo: str) -> str:
        """Get detailed info about a GitHub repository (stars, forks, language, description, etc).

        Args:
            repo(string): Repository in 'owner/repo' format, e.g. 'AstrBotDevs/AstrBot'
        """
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"{GITHUB_API}/repos/{repo}", headers=self._get_auth_headers()
            ) as resp:
                if resp.status != 200:
                    body = await resp.text()
                    return f"GitHub API error ({resp.status}): {body[:500]}"
                data = await resp.json()

        visibility = "Private" if data.get("private") else "Public"
        lines = [
            f"Name: {data.get('full_name', 'N/A')}",
            f"Visibility: {visibility}",
            f"Description: {data.get('description', 'N/A')}",
            f"Language: {data.get('language', 'N/A')}",
            f"Stars: {data.get('stargazers_count', 0)} | Forks: {data.get('forks_count', 0)}",
            f"Open issues: {data.get('open_issues_count', 0)}",
            f"Default branch: {data.get('default_branch', 'N/A')}",
            f"Created: {data.get('created_at', 'N/A')}",
            f"Last push: {data.get('pushed_at', 'N/A')}",
            f"Clone URL: {data.get('clone_url', 'N/A')}",
        ]
        return "\n".join(lines)

    @filter.llm_tool(name="github_create_repo")
    async def github_create_repo(
        self,
        event: AstrMessageEvent,
        name: str,
        description: str = "",
        private: str = "false",
    ) -> str:
        """Create a new GitHub repository under the authenticated account.

        Args:
            name(string): Repository name (e.g. 'my-project').
            description(string): Optional repository description.
            private(string): Set to 'true' for private repo, 'false' for public. Defaults to 'false'.
        """
        if not self.github_token:
            return "No GitHub token configured. Please set it in plugin config."

        payload = {
            "name": name,
            "description": description,
            "private": private.lower() == "true",
            "auto_init": False,
        }

        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{GITHUB_API}/user/repos",
                headers=self._get_auth_headers(),
                json=payload,
            ) as resp:
                data = await resp.json()
                if resp.status == 201:
                    return (
                        f"Repository created successfully!\n"
                        f"Name: {data.get('full_name')}\n"
                        f"URL: {data.get('html_url')}\n"
                        f"Clone URL: {data.get('clone_url')}\n"
                        f"Visibility: {'Private' if data.get('private') else 'Public'}"
                    )
                elif resp.status == 422:
                    return f"Failed to create repository: {data.get('message', 'Unknown error')} - {data.get('errors', [])}"
                else:
                    return f"GitHub API error ({resp.status}): {data.get('message', 'Unknown error')}"
