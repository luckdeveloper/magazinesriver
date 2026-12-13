## 个人使用

### 使用 GitHub Actions

1. Fork 本仓库到你的 GitHub 账号。
2. 打开 Fork 后仓库的 **Actions** 页面，按提示启用工作流。
3. 进入 **Settings → Actions → General → Workflow permissions**，选择 **Read and write permissions** 并保存。
4. 如果要用 The Economist：在 **Settings → Secrets and variables → Actions** 添加 `ECONOMIST_USERNAME`、`ECONOMIST_PASSWORD`（见下方说明）。
5. 返回 **Actions** 页面，在左侧选择要抓取的杂志工作流（The Economist / The New Yorker / TIME / Nature / New Scientist / Scientific American / Foreign Policy / Harper's Magazine / MIT Technology Review）。
6. 点击 **Run workflow**，可选填写日期或 TIME 杂志页面 URL，然后开始运行。

不填写参数时会尝试抓取最新一期。各杂志的参数含义不同：

| 杂志 | 参数含义 | 示例 |
| --- | --- | --- |
| The Economist | 日期，自动对齐到周六 | `2026-12-05` |
| The New Yorker | 日期，自动对齐到周一 | `2026-12-07` |
| TIME | **期号页面 URL** | `https://time.com/magazine/us/7362702/…/` |
| Nature | 只影响归档命名（日期取自当期页面） | — |
| New Scientist | 期号编号或期号页 URL | `3625` |
| Scientific American | 期号页面 URL | `https://www.scientificamerican.com/issue/sa/2026/12-01/` |
| Foreign Policy | 期号 ID | `411131563` |
| Harper's Magazine | 归档路径里的年月 | `2026/12` |
| MIT Technology Review | 期号页面 URL | — |

Scientific American 与 Harper's 是月刊：期号日期写成「年月」（标题里的 `[December 2026]`），归档统一记为当月 1 日（如 `20260701`），因此同一期无论跑几次都只会有一个 Release。Foreign Policy 的配方不带期号日期，归档日期就是运行日。

工作流成功后，PDF 和 EPUB 会出现在你自己 Fork 的 Releases 页面。`INDEX.md` 会在新刊发布后自动更新，也可以通过 **Update magazine index** 工作流手动刷新。

### The Economist 的额外要求

Calibre 内置的 The Economist 配方需要**有效订阅**：它会用账号密码登录 `economist.com`，并校验 `state-is-subscriber` Cookie，非订阅账号会直接报错。因此：

- 必须配置 `ECONOMIST_USERNAME`、`ECONOMIST_PASSWORD` 两个 Secret，否则 `te` 工作流会在开始抓取前就以明确提示退出；
- 配方使用 camoufox 浏览器（首次运行会下载浏览器内核，速度较慢），逐篇导航抓取，单期可能需要 1 小时以上，工作流已放宽到 120 分钟；
- 未配置 Secret 时，`te` 的定时任务会显示失败——这是预期行为，不是仓库故障。不需要 The Economist 的话，可以在 Actions 页面禁用该工作流。

Nature 只抓取当期页面对外公开的部分（多数研究全文与 PDF 需要订阅），配方本身不带登录。

### New Scientist 的配方说明

Calibre 内置的 new_scientist 配方停留在 2016 年，站点改版后选择器全部失效，因此本仓库自带 `new_scientist.recipe`：它直接解析当期页面，按 `Leaders / Features / News / Regulars` 分栏抓目录，期号日期与封面也取自该页面。只抓公开内容，付费文章正文会被截断（配方不做登录）。

### 在本地运行

本地运行需要安装 [Docker](https://www.docker.com/) 和 [act](https://github.com/nektos/act)，并准备一个对目标仓库具有写入权限的 GitHub Token。

可以在项目根目录创建 `.secrets` 文件：

```text
GITHUB_TOKEN=你的_GitHub_Token
```

然后运行：

```bash
# 抓取最新一期经济学人
./run_local.sh te

# 抓取指定日期
./run_local.sh te 你的_GitHub_Token 2024-05-04

# 其他杂志使用 ny / tm / na / ns / sa / fp / hm / mt
./run_local.sh ny

# New Scientist 指定期号
./run_local.sh ns 你的_GitHub_Token 3625
```

`.secrets`、生成的电子书和本地缓存均已加入 `.gitignore`。

## 自动更新

九本杂志都配置了定时工作流（月刊跑每月 1 日，其余按各自的出版节奏），也可以随时手动触发。同一期重复运行时，工作流会替换对应 Release 中的 PDF 和 EPUB，不会重复创建同名 Release。

## 主要组件

- [Calibre](https://calibre-ebook.com/) 负责抓取、EPUB 生成和 PDF 转换。
- GitHub Actions 负责定时运行、发布 Releases 和维护下载索引。
- Cloudflare WARP 用于改善 GitHub Actions 运行时的网络连接。

## 说明

本项目仅供个人学习和技术研究使用。使用者应自行确保对相关内容的抓取、存储和传播符合当地法律、网站条款及版权要求。
