# XVideo 项目推送流程

从任何设备接手时，从阶段 0 开始。规则适用于人工操作及代码代理。新设备先获取仓库文档，已有工作区先检查未提交内容。只在工作区干净并可快进时用 `git pull --ff-only --no-tags origin main` 更新本地 main。保留本地改动，禁止为对齐版本清空目录。

## 三种模式

| 模式 | 用户意图 | 远端动作 | 默认 Compose 拉取结果 |
| --- | --- | --- | --- |
| A · 日常推送 | 保存代码、文档或测试改动 | 推送 main，自动构建 edge，不打标签 | latest 保持原值 |
| B · 同版本刷新 | 让服务器获取当前修复，保留版本号 | main 验收通过后手动运行 Docker，发布 edge 和 latest | latest 更新，固定版本标签保留原值 |
| C · 正式发版 | 分配新的稳定版本 | 推送 main，验收后推送新的带注释标签 vX.Y.Z | 发布 X.Y.Z、X.Y、X 和 latest |

依据 [Docker 工作流](.github/workflows/docker.yml)。A 仍会构建镜像。B 不移动已有 Git 标签。C 的镜像版本不带 v。当前工作流没有独立的单元测试、安全扫描或 GitHub Release 创建任务。工作流变化时先同步本表与 [部署说明](DEPLOY.md)，再决定发布方式。

```mermaid
flowchart TD
  S[0 多设备同步] --> D[1 清理与文档] --> V[2 范围与版本核对] --> T[3 本地检查]
  T --> Q{4 展示确认卡并暂停}
  Q -->|需要修改| D
  Q -->|未批准| H[停在本地]
  Q -->|批准 A / B / C| P[5 推送候选 main 并核对构建]
  P -->|A| E[核验 edge]
  P -->|B| B[手动刷新 latest]
  P -->|C| C[发布新版本标签]
  E --> R{6 远端验收}
  B --> R
  C --> R
  P -->|构建失败| F[读取失败日志]
  R -->|失败| F --> D
  R -->|通过| G[回报提交、镜像摘要及升级条件]
```

## 0 · 同步并确认目标

在仓库根目录逐条执行。核对远端是预期仓库，输出记录中隐藏认证信息。

```sh
git status -sb
git remote get-url origin
git fetch --prune --no-tags origin
git rev-list --left-right --count origin/main...HEAD
git log --oneline origin/main..HEAD
git ls-remote origin refs/heads/main "refs/tags/v*"
```

基准仓库为 `vliso/X_videonice`。记录远端 main 完整 SHA。计数左侧为落后，右侧为本地领先。落后、分叉或当前分支不是 main 时，先保留改动并解决同步问题。未经确认不把功能分支直接推到 main。以远端标签为准，带注释标签比较 `^{}` 对应的提交。本机同名异指或独有标签单独报告，不批量推送标签，不强制覆盖。

## 1 · 清理本次变更

检查 `git diff`、`git diff --cached` 和 `git ls-files --others --exclude-standard`。清理本次引入的调试输出、无用代码与失效链接。检查 README、部署说明、配置示例、测试和快捷指令是否匹配。保留无关工作。仅按文件名暂存本次内容。

## 2 · 核对提交范围与版本

检查暂存差异及所有领先提交。排除 .env、Cookie、令牌、统计库、日志、下载文件、虚拟环境和构建缓存。若出现敏感值，先停止推送并处理泄漏，报告不展示原值。

A、B 不改正式版本号。C 先比较远端稳定标签、README 标题和 [更新日志](CHANGELOG.md)，确定比远端最新稳定版更高的版本。修复升补丁位，兼容功能升次版本，不兼容改动升主版本。同步 README 与 CHANGELOG，核对 Docker 构建参数。项目使用 Python，当前没有 VERSION 或 package.json。只在本地准备版本文件，阶段 5 才创建标签。

## 3 · 本地检查与候选提交

使用已安装项目开发依赖的 Python 环境。新环境先执行 `python -m pip install -r requirements-dev.txt`。

```sh
git diff --cached --check
git diff --cached --stat
python -m pytest -q
node --check static/app.js
node --check static/effects.js
```

涉及部署脚本时加跑 `bash -n scripts/deploy.sh`。改 Compose 时运行 `docker compose config --quiet`。涉及界面或解析时，验证手机和桌面布局、X 多媒体与 YouTube 选项。检查失败就修复并重跑，缺工具时明确报告未验证项。确认测试覆盖的是候选内容后，使用有意义的中文说明创建本地提交。已有候选提交时不创建空提交。

```sh
git rev-parse HEAD
git diff --check origin/main...HEAD
git diff --stat origin/main...HEAD
git status -sb
```

## 4 · 人工审批暂停点

展示下列卡片，填写真实值后停下等待回复。没有批准时不 push、不打标签、不触发工作流。换设备、换会话、改动候选、远端基线漂移或改变发布范围后重新出卡。若从 A 或 B 改选 C，先准备并验证版本变更，再展示新 SHA。

```text
推送前确认卡
仓库与分支    vliso/X_videonice · main
远端基线      <完整 SHA>
候选提交      <完整 SHA 和提交范围>
变更与影响    <文件数、功能、配置、数据卷、是否需迁移>
检查结果      <通过数、失败项、未验证项、标签差异>
建议模式      <A / B / C 和原因>
发布目标      <版本号、标签、会改变的镜像及回退摘要>
请选择        确认 A / 确认 B / 确认 C vX.Y.Z / 修改 / 取消
```

## 5 · 按批准的模式执行

再次核对 HEAD、工作区和 `git ls-remote origin refs/heads/main`。B、C 先用 `docker buildx imagetools inspect ghcr.io/vliso/x_videonice:latest` 保存旧摘要。所有模式都先执行以下操作，若该提交已经在 main 则复核已有构建。

```sh
git -c push.followTags=false push origin HEAD:refs/heads/main
git ls-remote origin refs/heads/main
gh run list --workflow docker.yml --branch main --event push --commit <候选SHA>
gh run watch <运行ID> --exit-status
```

尖括号表示运行前必须替换的参数。没有 gh 时使用 [Actions 页面](https://github.com/vliso/X_videonice/actions/workflows/docker.yml) 按事件、分支、提交核验。等待构建成功再继续。A 直接进入阶段 6。B、C 再核对远端 main 等于批准的 SHA，确认没有并行发布任务。

**B · 同版本刷新**。以 main 为来源触发一次手动构建，核对该次运行的 headSha。禁止重打旧标签。

```sh
gh workflow run docker.yml --ref main -f publish_latest=true
gh run list --workflow docker.yml --event workflow_dispatch --commit <候选SHA>
gh run watch <本次手动运行ID> --exit-status
```

**C · 正式发版**。将下方 vX.Y.Z 全部替换为批准的稳定版本。确认本地和远端均无同名标签，标签指向确切的候选提交。若目标已存在，核对历史运行，不覆盖或重复发布。

```sh
git tag -l vX.Y.Z
git ls-remote origin refs/tags/vX.Y.Z
git tag -a vX.Y.Z <候选SHA> -m "发布 vX.Y.Z：本次变更摘要"
git push origin refs/tags/vX.Y.Z
git ls-remote origin "refs/tags/vX.Y.Z^{}"
gh run list --workflow docker.yml --event push --commit <候选SHA>
gh run watch <本次标签运行ID> --exit-status
```

## 6 · 远端验收与交接

1. 核对远端 SHA。用 `gh run view <运行ID> --json headSha,event,conclusion,url,jobs` 检查两种架构的 build、冒烟测试和 merge。标签构建与 main 构建可能具有相同 SHA，必须区分触发来源。
2. 从 merge 日志取本次发布摘要。对目标标签逐一执行 `docker buildx imagetools inspect ghcr.io/vliso/x_videonice:<标签>`，核对 linux/amd64、linux/arm64 和摘要。B 的 edge 与 latest 应一致，C 的四个正式镜像标签应一致。A 不宣称 latest 已更新。
3. 未完成时报告等待状态。失败用 `gh run view <运行ID> --log-failed` 定位，修复代码后回到阶段 1 并重新审批。若只是网络失败，先核对远端是否已收到提交或标签。不要通过重写历史重试。
4. 回报模式、提交链接、运行链接、目标标签、镜像摘要和服务器是否可以更新。部署单独授权。需要回退时，服务器可将 XVIDEO_IMAGE 固定为 `ghcr.io/vliso/x_videonice@sha256:<旧摘要>`，保留 usage-data 卷。操作步骤见 [部署说明](DEPLOY.md)。
