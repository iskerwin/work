# Work

一个面向个人的工作 Skill。用自然语言处理文档、资料、项目和票据。

将仓库放入 ~/Developer/work，在本机 Skill 目录注册 SKILL.md。按需读取 references。templates/catalog.toml 是分类和旧名词表；实际文档与专用工具由本机提供。examples 只含虚构示例。真实公司资料、项目映射和日志放在仓库外。需要 Python 3.12 或更高版本，标准库即可。

- 用 Zed 或 Vim 打开 ~/.config/work/settings.toml、companies/<id>.toml 和 projects.toml。项目字段为 id、company、folder、pm、site、confirmed。folder 相对 Work，pm 和 site 相对实际笔记库。未核实的映射留空且 confirmed 为 false。
- 在仓库内执行 uv run --no-project tools/core.py，检查配置和命名预览。工具不会改业务文件。
- 在已有 log.jsonl 的工作区执行 uv run --no-project ~/Developer/work/tools/review.py 查看复盘。
- 在仓库内执行 uv run --no-project python -m unittest discover -s tests。不要提交真实模板、日志、客户资料或个人配置。

检查工具只做预览。已验收目录按现有规则维护。正式迁移需先确认项目身份、写入来源、关联文件、恢复清单和外部工具兼容性。关闭自动调度后按需检查引用。

## 安装与隐私边界

公开目录只提供 Skill、通用规则、分类、检查模块、测试和空白示例。母版和业务数据由本机提供。按任务直接核对原件，缺少必要数据时保留待确认项。无需添加工作命令。

Work 根目录按业务编号直接分组，项目 folder 以 Work 为根。公司和项目通过固定 ID 关联，签约、报价、采购主体按已核实的角色单独登记，见 references/projects.md。

1. 将 examples/settings.toml 复制到 ~/.config/work/settings.toml，设置实际资料和笔记根目录。
2. 将 examples/company.toml 复制到 ~/.config/work/companies/demo.toml，按公司更换文件名和 id。将 examples/projects.toml 复制到 ~/.config/work/projects.toml。以上均为 UTF-8 纯文本，使用 Zed 或 Vim 编辑，私有目录和文件分别设为 700、600。
3. 本机索引放在 ~/.local/state/work，模板入口放在 ~/.local/share/work/模板库。业务数据、配置和恢复备份都不放在仓库内。
4. 对外发布前按公开文件清单逐项核对，不包含 Git 历史、本机路径、凭据、合同号、开票资料、业务样本或符号链接。新文件需先审阅，再显式加入 .gitignore 的公开清单。

## 验收

在本机仓库使用 git config core.hooksPath .githooks 启用提交前检查。检查程序核对暂存文件、示例配置及常见私有信息格式，不能替代人工审查。使用 uv sync --frozen 和 uv run --frozen python -m unittest discover -s tests 复测。历史记录、实际配置、母版和本机内部程序均不随包发布。

## 本机运行

可选的保险库工具由独立仓库 [vault](https://github.com/iskerwin/vault) 提供。macOS 上在 ~/Developer/vault 执行 `uv sync --frozen`，将 ~/.config/work/bin/vault 链接至 ~/Developer/vault/.venv/bin/vault，按需调用。日常业务按规则、母版和原件办理。映像和本机配置需另行私密备份。公开包用经过检查的提交导出，禁止压缩整个工作目录。资料索引按操作刷新，无需常驻进程。
## 本机模板登记

由管理员核对模板来源和范围后使用 tools.checks.templates 只读列出本机条目。逐项审阅后把结果按 TOML 的 [[template]] 数组存入 ~/.config/work/templates.toml，权限 600。每条保留 kind、company、version、preview、path 和 sha256。公司版使用本机公司模板目录的当前版本登记。更换模板先核差异和授权，备份原登记，只更新确认过的条目。日常选择不会自动修改指纹。登记、真实母版和核算结果一律不放入公开包。
