# TraceKit · Issue 自动分类、缺陷分析与开发辅助系统

TraceKit 把问题报告、分诊、修复源码和验收记录放在同一个项目里。成员可以下载当前版本，在本地修改后上传完整项目，随工单一起送验。管理者能查看文件差异、退回修复或在验收通过后发布新版本。

## 先跑通一次验收

建议使用 Python 3.12 和独立虚拟环境。克隆仓库或解压源码 ZIP 后，进入包含 `run.py` 的目录。助教或自动化测试可直接执行前两条命令，第三条用于手动体验。

```bash
python -m pip install -r requirements.txt
python tools/verify.py
python run.py
```

出现 **`TRACEKIT_VERIFY_OK`** 表示临时服务已跑通登录、版本上传、工单流转、差异比较、发布和历史下载等检查。脚本使用临时数据库和随机本机端口，结束后关闭服务。安装依赖后，这条流程可离线运行，无需 Docker、GPU、模型或 API 密钥。

手动访问 [单机版](http://127.0.0.1:5090)。演示账号为平台管理者 `admin` 和普通用户 `yurong`、`ligen`、`jiangqichun`，统一密码 `trace123`。演示数据为模拟数据，请勿上传私密源码或凭据。

## 选择运行方式

| 适用场景 | 启动入口 | 默认地址 | 数据位置 |
| --- | --- | --- | --- |
| 课程分布式演示 | 在已配置 WSL 的 Windows 上双击 `启动分布式.bat`，其他环境见[部署指南](docs/部署指南.md) | [18090](http://127.0.0.1:18090) | PostgreSQL 和 RustFS 持久卷，Redis 缓存 |
| 本地试用、快速验收 | `python run.py` 或 `启动系统.bat` | [5090](http://127.0.0.1:5090) | 默认 `data/demo-v3.db` |
| Python 多进程演示 | `python run_cluster.py` | [5080](http://127.0.0.1:5080) | 默认与单机演示共用 SQLite |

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
