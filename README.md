# TraceKit · Issue 自动分类、缺陷分析与开发辅助系统

TraceKit 把问题报告、分诊、修复源码和验收记录放在同一个项目里。成员可以下载当前版本，在本地修改后上传完整项目，随工单一起送验。管理者能查看文件差异、退回修复或在验收通过后发布新版本。

**课程评审**　[设计报告](docs/设计报告.md)第 3 章可手算分类与相似度，第 4 章展示领域模型、并发处理和发布状态，第 5.2 节提供一条可运行的工单流程。安装 `requirements-test.txt` 后执行 `python -m pytest -q tests/test_design.py`，可直接验证文中的七个请求。完整覆盖范围见[测试报告](docs/测试报告.md)。

## 第一次运行

只想看系统或交给助教验收，先用单机版。准备 [Python](https://www.python.org/downloads/)（推荐 3.12）、现代浏览器和可写的项目目录。第一次安装依赖需要能访问 Python 包源。单机版自动建库，无需单独安装数据库、Docker、Node.js 或大模型，也不用创建 `.env`。

1. 从 GitHub 下载 ZIP 并**完整解压**，或运行 `git clone https://github.com/DING15268224220/Issue_Platform.git`。私有仓库需要读取权限，传给没有权限的测试环境时可提供完整源码 ZIP。
2. 打开含有 `run.py`、`requirements.txt` 和 `tools` 的文件夹，在这里打开终端。Windows 可在文件夹地址栏输入 `powershell` 回车。
3. 按自己的系统运行下面一组命令。任一步报错先停下，参照[部署指南的环境检查和排错表](docs/部署指南.md)。已经装好 Python 的 Windows 用户也可双击 `启动系统.bat` 选择 1 进入演示。

### Windows PowerShell

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe tools/verify.py
.\.venv\Scripts\python.exe run.py
```

### Linux 或 macOS 终端

```bash
python3 --version
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python tools/verify.py
.venv/bin/python run.py
```

**助教或 AI 验收**　运行到 `TRACEKIT_VERIFY_OK` 即可结束，省略最后一行。脚本使用临时数据库和随机回环端口，自动检查首页资源、登录、工单送验、源码比较、发布和新旧版本下载，退出后自动停服。安装依赖后可以离线执行。完整测试见[测试报告](docs/测试报告.md)。

**人工体验**　执行最后一行并保持终端开启，打开 [http://127.0.0.1:5090](http://127.0.0.1:5090)。选择「平台管理者」登录 `admin`，或选择「普通用户」登录 `yurong`、`ligen`、`jiangqichun`，统一演示密码 `trace123`。按 Ctrl+C 停止，下次只需再执行最后一行。演示环境请勿存放私密源码或凭据。

## 选择运行方式

| 适用场景 | 启动入口 | 默认地址 | 数据位置 |
| --- | --- | --- | --- |
| 课程分布式演示 | 在已配置 WSL 的 Windows 上双击 `启动分布式.bat`，其他环境见[部署指南](docs/部署指南.md) | [18090](http://127.0.0.1:18090) | PostgreSQL 和 RustFS 持久卷，Redis 缓存 |
| 本地试用、快速验收 | `python run.py` 或 `启动系统.bat` | [5090](http://127.0.0.1:5090) | 默认 `data/demo-v3.db` |
| Python 多进程演示 | `python run_cluster.py` | [5080](http://127.0.0.1:5080) | 默认与单机演示共用 SQLite |

**分布式日常启动**　请在原部署目录双击 `启动分布式.bat`。服务已就绪就直接打开，已停止时优先复用本地镜像。首次没有镜像时需要联网。拉取新版代码后请在原目录用 PowerShell 执行 `.\启动分布式.bat --build`，否则仍使用本机已构建的版本。

Docker 与 SQLite 数据彼此独立。以上地址均指运行程序的电脑。其他人需要取得仓库读取权限或完整源码包，在自己的环境启动。

## 文档导航

| 想了解什么 | 从这里开始 |
| --- | --- |
| 每个界面怎么用，如何上传整包、关联仓库、送验和发布 | [使用指南](docs/使用指南.md) |
| 如何安装、启动、创建团队账号、升级和排查故障 | [部署指南](docs/部署指南.md) |
| 角色、用例、业务规则、验收标准 | [需求分析](docs/需求分析.md) |
| 分类算法、权限、版本状态、分布式架构和 HTTP 接口 | [设计报告](docs/设计报告.md) |
| 助教复现命令、测试覆盖、结果和限制 | [测试报告](docs/测试报告.md) |
| 历次实现、部署变更和升级注意事项 | [改动记录](docs/改动记录.md) |

## 项目版本与外部仓库

- 在「项目版本」上传 ZIP 或项目文件夹。管理者直接上传会发布，受派成员从处理中的工单上传候选版本。**验收通过后仍需管理者手动发布**。所有登录账号均可下载已发布源码。
- 管理者可关联 GitHub、Gitee、GitLab 的公开 HTTPS 仓库，按需单向拉取。平台不向远端推送，也不自动合并或执行上传的代码。
- 「导入 GitHub Issues」接入问题记录，支持[离线 JSON 示例](docs/examples/github-issues.json)。「发布检查」汇总工单风险，不会部署程序。

![项目版本和历史记录](docs/images/versions.png)

核心代码见 [backend](backend) 和 [frontend](frontend)，运行与验收工具见 [tools](tools)，回归用例见 [tests](tests)。[截图](docs/images)和[示例数据](docs/examples)随文档维护。图标许可见 [Lucide 许可](frontend/LUCIDE-LICENSE.txt)。
