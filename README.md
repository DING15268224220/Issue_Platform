# TraceKit · Issue 自动分类、缺陷分析与开发辅助系统

## 助教与自动化验收快速入口

拿到源码后，先在有 Python 3.12 的环境中进入仓库根目录。仓库若限制访问，请先取得读取权限，或使用提供的源码 ZIP。默认功能无需 Docker、GPU、模型文件或 AI 密钥。安装依赖后可全程离线进行核心验收。

```bash
python -m pip install -r requirements.txt
python tools/verify.py
python run.py
```

第二条命令自动启动临时服务并执行登录、工单流转、源码上传、文件差异、审批发布与历史下载，成功标记为 `TRACEKIT_VERIFY_OK`。第三条命令供人工操作，浏览器访问 [http://127.0.0.1:5090](http://127.0.0.1:5090)，管理员 admin，普通用户 yurong，演示密码 trace123。只运行测试时可省略第三条。

## 项目版本

左侧「项目版本」支持上传本地 ZIP、文件夹，或关联 GitHub、Gitee、GitLab 公开仓库后手动拉取。远程访问需要联网，建议安装 Git。修复版本可以随工单送验，管理者验收后发布。历史版本可比较、预览和下载。已发布的源码对所有平台登录用户开放，请先移除私密数据。平台不会把修改推回外部仓库。

[操作说明和验收流程](版本管理与验收.md) · [界面截图](docs/versions.png) · [差异预览](docs/version-diff.png)

## 本机 Docker 分布式版

双击 **启动分布式.bat** 后访问 [http://127.0.0.1:18090](http://127.0.0.1:18090)。以平台管理者 `admin` / `trace123` 登录，在「分布式监控」查看两台 Web、两台 Worker、PostgreSQL、Redis、RustFS 与事件投递情况。双击 **停止分布式.bat** 保留数据并关闭此项目。

详见 [分布式部署与验收](分布式部署与验收.md)。下方单机版和 Python 多进程版保留独立的 SQLite 数据。

**V3 · 两种登录身份**　普通用户提交、跟踪和处理与自己相关的 Issue，平台管理者统一分派并验收。内置 AI、相似案例和导出遵循当前账号的工单可见范围。

[登录页](docs/login.png) · [余容的个人工作台](docs/member.png) · [丁沈昊的成员负载页](docs/team.png)

[需求分析](需求分析.md) · [设计报告](设计报告.md) · [测试报告](测试报告.md) · [分诊示例](docs/detail.png) · [手机布局](docs/mobile.png)

![TraceKit 项目概览](docs/dashboard.png)

## 在项目里直接提问

![AI 助手](docs/assistant.png)

在左侧进入 **AI 项目助手**，也可以打开工单点击 **问 AI**。发送时按 Enter，换行用 Shift+Enter。蓝色卡片内的模型建议可能出错，请点击工单核对。适合从以下问题开始。

- “这个平台有什么功能？”“怎样创建项目？”“我怎么提交验证？”
- “哪些问题最紧急？”“哪个模块的未关闭缺陷最多？”“成员的工作量如何？”（仅平台管理者）
- 在 Atlas Web 演示项目中问“#82 为什么是这个优先级？”，再追问“它怎么修复，有类似案例吗？”
- “帮我总结本周的发布风险。”平台管理者在发布检查页可以下载 Markdown 周报。

**启用本地千问**　Windows x64 推荐 Python 3.12。首次从仓库或 ZIP 安装时，双击 **安装本地AI.bat**。它在项目内建立虚拟环境并下载约 1.12 GB 的 [Qwen2.5-1.5B-Instruct GGUF](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF) 量化模型，需预留约 2 GB 磁盘。安装后用 **启动系统.bat** 重新启动。进入助手，勾选底部的“千问 1.5B · 本机推理”即可。无需 API 密钥。未安装、关闭推理或模型忙时仍可使用内置检索。

也可在已激活的项目虚拟环境下运行以下命令。

```powershell
python -m pip install -r requirements-ai.txt
python install_ai.py
python run.py --open
```

下载脚本从 ModelScope 或 Hugging Face 分段下载，重新执行可续传，结束后验证 SHA-256。模型仅存放在本机 data 目录，未提交 Git。问答服务只读当前项目，不把问题或工单发送到外部模型。对话最多保留 24 轮，刷新、切换账号或项目后清空。上轮问题与焦点工单可帮助理解追问。

[真实模型回答示例](docs/reply.png) · [五列看板](docs/board.png) · [发布检查](docs/release.png)

## 快速开始

Windows 安装 Python 3.10 或更高版本并加入 PATH，下载或克隆项目后双击 **启动系统.bat**。选择 1 启动网页演示，选择 2 使用 Edge 或 Chrome 桌面窗口。缺少运行库时启动器会尝试创建项目虚拟环境并联网安装。运行期间保持终端开启。

也可在项目根目录用 PowerShell 手动启动。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py --open
```

浏览器地址为 [http://127.0.0.1:5090](http://127.0.0.1:5090)。如端口被占用，可在启动命令末尾添加 `--port 5091`。按 Ctrl+C 停止。其他系统可在 Python 虚拟环境中执行 `python -m pip install -r requirements.txt` 和 `python run.py`。常规使用无需 Node.js 或模型 API 密钥。

## 三分钟走完一次协作流程

登录页可以一键选择演示身份。统一演示密码为 `trace123`。切换身份时点击左下角退出按钮。

| 账号 | 姓名 | 角色 | 可体验的操作 |
| --- | --- | --- | --- |
| yurong | 余容 | 普通用户 | 创建工单、看自己的提交进度和受派任务 |
| ligen | 李根 | 普通用户 | 处理本人任务、完成清单并送验 |
| jiangqichun | 蒋奇纯 | 普通用户 | 切换账号对比待办与查询范围 |
| admin | 丁沈昊 | 平台管理者 | 分派和验收、团队负载、项目管理、导入与审计 |

三位普通用户权限相同。下列分工仅用于演示。示例姓名与任务数据不代表真实工作记录。手动登录时选择对应身份，快捷按钮会使用所选账号的实际身份。

1. 用 **余容** 登录 Atlas Web，新建“登录后刷新页面偶发 401 错误”，填写复现模板并记下编号。
2. 切换至 **丁沈昊**，在管理总览打开待分诊工单。确认类型、优先级和模块，将任务分派给李根。
3. 用 **李根** 进入“我的任务”，开始处理。完成清单，填写解决方案和测试结果后提交验证。
4. 用 **蒋奇纯** 搜索同一编号，或向 AI 提问。她没有提交或受派这张工单，因此不会看到内容。
5. 用 **丁沈昊** 打开“待我审核”，填写结论后验证通过或退回。余容可在“我提交的”跟踪进度，李根可查阅结案方案。

![个人工作台](docs/member.png)

## 新版工作视图

1. **看板**　Issue 列表或我的任务中选择“看板”，按待分诊、待处理、处理中、待验证、已关闭分列。点击卡片在原权限约束下处理，切换到列表仍保留筛选。
2. **发布检查（管理端）**　汇总 P0、P1、积压缺陷与待验证四组工单，按相应风险给出可核对的建议。一个工单可能出现在多个组里。
3. **周报（管理端）**　下载最近 7×24 小时的新增与有效关闭统计、未关闭数量、风险和结案清单。

## 特色与限制

- **证据可核对**　中英文规则、标题前缀与同项目已分诊案例共同评分。保留原始预测，可回看人工改判。分数不代表准确概率。
- **案例可复用**　展示共同词片、相似度、已关闭方案和按模块生成的回归清单。系统不执行 Issue 中的代码，不自动提交修复。
- **风险可下钻（管理端）**　高优先级队列、72 小时积压、模块排行和趋势均来自项目数据。日期选择影响趋势与小图，其他指标按当前项目全量计算。
- **导入可重试**　平台管理者输入 `owner/repo`，读取 GitHub 公开仓库最近创建的最多 30 条开放记录并排除 PR。只读新增，不会回写或持续同步。在线模式受匿名请求限额影响。
- **离线导入（管理端）**　填写 `demo/sample` 并选择 [docs/example.json](docs/example.json)。首次新增 3 条，再次导入应跳过 3 条。也可以使用自己的 GitHub Issues 格式 JSON 数组，每条含正整数 number、字符串 title 和可选 body。最多 30 条、100000 字节。离线文件来源由提交人声明，系统不验证远端真实性。

## 使用空白团队库

演示模式包含公开体验密码与合成工单。请勿放入敏感信息。团队模式使用独立数据库，首次按以下方式创建账号。密码由终端交互输入，长度 10–128 字符。以下命令假设已激活安装依赖的 Python 环境。

```powershell
python run.py --add admin 丁沈昊 平台管理者
python run.py --add yurong 余容 普通用户
python run.py --add ligen 李根 普通用户
python run.py --add jiangqichun 蒋奇纯 普通用户
python run.py --team --open
```

平台管理者可通过左上角项目下拉菜单创建项目。项目名称与人员目录团队共享，普通用户只能读本人提交或当前受派工单。系统默认仅监听本机。演示环境中的快捷登录允许任何体验者切换身份，请仅在团队模式存放真实业务数据。

**版本升级**　V3 演示库使用 `data/demo-v3.db`。旧版 `data/demo.db` 原样保留，不混入新版演示。团队模式继续使用 `data/team.db`，检测到旧身份时先生成 `data/team.db.before-v3` 备份，再将原负责人映射到平台管理者，其他旧身份映射到普通用户。升级后应检查是否具备管理账号。请停止旧进程后再升级。

## 可靠投递与接口幂等（V4 基础设施）

写接口支持 `Idempotency-Key` 请求头：同一个键重复提交只执行一次，重试回放第一次的结果，响应头带 `Idempotent-Replay: 1`。适合网络超时后重发建单或状态推进请求，不会建出两张工单，版本号也不会多跳一步。键由 1–90 位字母、数字或 `. _ : ~ -` 组成，按用户和接口路径隔离；业务失败会撤销占位，改正后用同一个键仍可重试。

每次业务变更都在同一事务内写入一条 outbox 消息。投递由独立 worker 完成，可与 Web 进程分别启动。

```powershell
python run.py --dispatch                     # 默认累计 5 次失败后转死信
python run.py --dispatch --max-attempts 8
```

投递失败按 2/4/8/16/32/60 秒指数退避，不再下一轮立刻重打下游；累计到上限转入死信（dead）并保留错误信息。管理端 `GET /api/projects/<id>/outbox` 查看待投递、死信与统计，`POST /api/projects/<id>/dispatch` 立即投递一批，`POST /api/projects/<id>/requeue` 把死信重置为待投递。写请求仍需 `X-TraceKit: 1` 请求头与 JSON 请求体。

## 原有 Python 多进程演示（SQLite）

同一份代码有两种跑法：上面的单进程模式保持不变，也可以拆成三个角色，共用同一个 SQLite 文件（WAL 模式）。

| 角色 | 启动命令 | 职责 |
| --- | --- | --- |
| 网关 | `python run.py --gateway --upstream http://127.0.0.1:5081,http://127.0.0.1:5082 --port 5080` | cookie 会话、静态页面、身份签名、轮询转发、健康聚合 |
| Issue 实例 | `python run.py --issue --port 5081` | 无状态业务处理，只认网关注入的签名身份头 |
| Worker | `python run.py --dispatch` | 独立进程投递 outbox 消息，可多开 |

一条命令起全套，浏览器访问 http://127.0.0.1:5080：

```powershell
python run_cluster.py             # 网关 5080 + 实例 5081/5082 + 一个 worker
python run_cluster.py --issues 3  # 再扩一个实例
```

三个设计取舍值得说明：

- **实例无状态**　会话只存在网关签名的 cookie 里，实例凭 `X-TraceKit-Actor` 与 HMAC-SHA256 签名识别用户。签名绑定请求路径、60 秒过期，所以绕过网关直连 5081/5082 一律 401，拿 A 接口的签名去打 B 接口也无效。实例重启或增减不影响任何人登录。
- **共用一个库**　`journal_mode=WAL` 加 `busy_timeout=5000`，多实例可并发读写；工单版本号乐观锁与 `Idempotency-Key` 都落在库层面，跨实例不会重复建单。
- **可观测与降级**　网关生成 `X-Request-Id` 贯穿日志与错误响应，`X-Served-By` 标出实际处理请求的实例，`/healthz` 汇总各实例状态。某个实例不可用时网关自动换下一个；全部不可用才返回 502，健康检查返回 503。

密钥首次运行生成在 `data/session.key` 与 `data/service.key`，可用 `TRACEKIT_SECRET`、`TRACEKIT_SERVICE_SECRET` 覆盖；`TRACEKIT_ISSUES` 可直接给出实例列表，省掉 `--upstream`。数据库路径可用 `TRACEKIT_DATABASE` 覆盖，默认仍为 `data/demo-v3.db`（演示）或 `data/team.db`（团队）。

## 验证与目录

[测试报告](测试报告.md)提供复现命令。`backend/` 含 API、规则引擎和 SQLite 存取，`frontend/` 含网页与本地图标，`tests/` 含接口、浏览器和样例评估，`docs/` 含演示截图与示例文件。图标使用 Lucide，许可见 [LUCIDE-LICENSE.txt](frontend/LUCIDE-LICENSE.txt)。
