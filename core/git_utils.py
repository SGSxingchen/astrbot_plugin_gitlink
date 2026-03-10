"""Git utility functions - async subprocess wrappers and helpers."""

import asyncio
import os
from pathlib import Path


async def run_git(*args, cwd=None, timeout=120, env=None):
    """Run a git command asynchronously and return (stdout, stderr, returncode)."""
    full_env = os.environ.copy()
    if env:
        full_env.update(env)
    proc = await asyncio.create_subprocess_exec(
        "git",
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=cwd,
        env=full_env,
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.communicate()
        return "", "Command timed out", -1
    return (
        stdout.decode(errors="replace"),
        stderr.decode(errors="replace"),
        proc.returncode,
    )


def safe_path(repo_path: Path, relative: str) -> Path:
    """Ensure the resolved path doesn't escape repo_path."""
    target = (repo_path / relative).resolve()
    if not str(target).startswith(str(repo_path.resolve())):
        raise ValueError("Path traversal detected")
    return target


def truncate(text: str, max_len: int = 3000) -> str:
    if len(text) <= max_len:
        return text
    return text[:max_len] + f"\n... (truncated, {len(text)} chars total)"


def inject_token_to_url(url: str, token: str) -> str:
    """Inject token into a GitHub HTTPS URL for authenticated clone."""
    if not token:
        return url
    if url.startswith("https://github.com"):
        return url.replace(
            "https://github.com", f"https://x-access-token:{token}@github.com"
        )
    elif url.startswith("https://") and "github" in url:
        return url.replace("https://", f"https://x-access-token:{token}@")
    return url


def sanitize_output(text: str, token: str) -> str:
    """Remove token from any output to prevent leaking."""
    if token:
        text = text.replace(token, "***")
    return text
