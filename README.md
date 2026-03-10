# astrbot_plugin_gitlink

AstrBot 插件：链接 Git 仓库与 GitHub 账户的 LLM 工具集。

## 功能

为 LLM Agent 提供以下工具：

### Git 本地操作（读取）
- `git_clone` / `git_clone_full` — 克隆仓库（浅克隆/完整历史）
- `git_list_local_repos` — 列出已克隆的仓库
- `git_browse` — 浏览仓库目录结构
- `git_read_file` — 读取仓库文件内容
- `git_log` / `git_log_detail` — 查看提交历史
- `git_pull` — 拉取最新更改
- `git_diff` — 查看变更差异
- `git_search` — 在仓库中搜索关键词
- `git_branches` — 列出分支
- `git_checkout` — 切换分支/标签
- `git_delete_repo` — 删除本地仓库

### Git 本地操作（写入）
- `git_init_repo` — 初始化新的本地仓库
- `git_add` — 暂存文件（git add）
- `git_commit` — 提交更改
- `git_add_remote` — 添加/更新远程仓库地址
- `git_push` — 推送到远程仓库
- `git_status` — 查看工作区状态

### GitHub API
- `github_whoami` — 查看当前 GitHub 账户信息
- `github_list_repos` — 列出仓库
- `github_repo_info` — 查看仓库详细信息
- `github_create_repo` — 创建新的 GitHub 仓库

## 配置

在 AstrBot WebUI 插件配置中设置：

| 配置项 | 说明 |
|--------|------|
| `github_token` | GitHub Personal Access Token，用于私有仓库访问和提高 API 速率限制 |
| `github_username` | GitHub 用户名 |

## 安装

通过 AstrBot 插件市场安装，或手动放置到 `data/plugins/astrbot_plugin_gitlink/` 目录。

## 依赖

- aiohttp
