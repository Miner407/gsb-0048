# 本地知识库文档差异审阅工具 (docdiff)

用于对比两个版本的知识库文档，自动识别新增、删除、移动、改写和标题层级变化等差异，并提供完整的审阅管理和报告导出功能。

## 功能特性

- **文档解析与索引**：支持 Markdown 和纯文本格式，按章节和段落建立索引
- **智能差异识别**：识别 5 种差异类型：新增、删除、移动、改写、标题层级变化
- **审阅管理**：为每个差异项设置影响等级、负责人、审阅状态和处理意见
- **灵活筛选**：按目录、标签、影响等级、审阅状态、差异类型筛选差异
- **审阅批次**：创建审阅批次，分配差异项，跟踪批次审阅进度
- **质量分析**：多维度计算风险优先级，识别高风险差异
- **报告导出**：支持 Markdown、CSV、JSON 三种格式导出差异报告和进度报告

## 安装依赖

```bash
pip install -r requirements.txt
```

依赖清单：
- click >= 8.1.0（命令行框架）
- tabulate >= 0.9.0（表格输出）

## 快速开始

### 1. 初始化数据库

```bash
# 初始化数据库（默认路径: ./docdiff.db）
python -m docdiff init

# 强制重置数据库（删除已有数据）
python -m docdiff init --force

# 指定数据库路径
python -m docdiff init --db ./my_docdiff.db
```

### 2. 导入旧版文档

```bash
# 导入第一个版本（无对比基准）
python -m docdiff import ./examples/v1_old --name v1.0 --desc "初始版本"

# 导入时显示首版统计
python -m docdiff import ./docs/v1 --name "v1.0 生产版" --desc "生产环境文档"
```

### 3. 导入新版文档并自动对比

```bash
# 导入新版本并与旧版本自动对比（通过 --base 指定对比基准）
python -m docdiff import ./examples/v2_new --name v2.0 --desc "功能迭代版本" --base v1.0

# 使用版本 ID 作为对比基准
python -m docdiff import ./docs/v2 --name v2.0 --base 1

# 指定数据库路径
python -m docdiff import ./docs/v2 --name v2.0 --base v1.0 --db ./my_docdiff.db
```

### 4. 查看所有版本

```bash
python -m docdiff versions
```

输出示例：
```
  ID  名称    描述        创建时间
----  ------  ----------  -------------------
   1  v1.0    初始版本    2024-01-15 10:30:00
   2  v2.0    功能迭代    2024-01-16 14:20:00
```

### 5. 分析并显示版本差异

```bash
# 对比两个版本
python -m docdiff diff --new v2.0 --old v1.0

# 使用版本 ID 对比
python -m docdiff diff --new 2 --old 1
```

输出示例：
```
[Stats] 差异统计:
   新增: 15
   删除: 8
   改写: 23
   移动: 5
   标题层级变化: 3
   未变化: 120

  ID  类型    文件         章节         影响    状态    负责人    内容摘要
----  ------  -----------  -----------  ------  ------  --------  -----------------------
   1  新增    api_ref...   GET /us...   中      待审阅  -         新增用户列表接口...
   2  改写    user_gu...   安装步骤     高      审阅中  张三      Python 3.8+ 及以...
...
```

### 6. 查看单条差异详情

```bash
# 查看 ID 为 5 的差异详情
python -m docdiff show 5

# 指定数据库
python -m docdiff show 5 --db ./my_docdiff.db
```

### 7. 筛选差异

```bash
# 按目录筛选
python -m docdiff filter --new v2.0 --old v1.0 --directory deployment/

# 按影响等级筛选
python -m docdiff filter --new v2.0 --old v1.0 --impact critical

# 按审阅状态筛选
python -m docdiff filter --new v2.0 --old v1.0 --status pending

# 按差异类型筛选
python -m docdiff filter --new v2.0 --old v1.0 --type modified

# 按标签筛选
python -m docdiff filter --new v2.0 --old v1.0 --tags API,部署

# 多条件组合筛选
python -m docdiff filter --new v2.0 --old v1.0 \
    --directory api/ --impact high --status reviewing
```

### 8. 更新审阅状态

```bash
# 更新单条差异的审阅信息
python -m docdiff review 5 --impact high --assignee 张三 --status reviewing --comment "需要确认"

# 批量更新多条差异
python -m docdiff review 5 6 7 --impact medium --assignee 李四 --status approved

# 更新已存在的审阅记录（保留其他字段）
python -m docdiff review 5 --status resolved --comment "已确认修改"
```

可选参数值：
- `--impact`: critical (严重), high (高), medium (中), low (低)
- `--status`: pending (待审阅), reviewing (审阅中), approved (已通过), rejected (已退回), resolved (已解决)

### 9. 审阅批次管理

```bash
# 创建审阅批次
python -m docdiff batch create --name "v2.0 第一轮审阅" \
    --new v2.0 --old v1.0 \
    --owner 张三 \
    --deadline 2024-02-01 \
    --target-rate 0.8 \
    --status active

# 列出所有批次
python -m docdiff batch list

# 查看批次详情
python -m docdiff batch show 1

# 将差异项分配到批次
python -m docdiff batch assign 1 --diff-ids 5 6 7 8

# 从批次中移除差异项
python -m docdiff batch unassign 1 --diff-ids 8

# 按目录批量分配
python -m docdiff batch assign 1 --directory api/ --new v2.0 --old v1.0

# 查看批次进度统计
python -m docdiff batch stats 1
```

### 10. 差异质量分析

```bash
# 分析所有差异的风险优先级
python -m docdiff quality analyze --new v2.0 --old v1.0

# 查看高风险差异清单
python -m docdiff quality high-risk --new v2.0 --old v1.0

# 按批次筛选高风险差异
python -m docdiff quality high-risk --batch 1

# 按目录和风险等级筛选
python -m docdiff quality high-risk --new v2.0 --old v1.0 \
    --directory api/ --risk-level critical

# 按负责人筛选缺少负责人的高风险差异
python -m docdiff quality high-risk --new v2.0 --old v1.0 --no-assignee
```

### 11. 导出差异报告

```bash
# 导出 Markdown 格式
python -m docdiff export --new v2.0 --old v1.0 --format markdown -o ./output_reports/diff_report.md

# 导出 CSV 格式
python -m docdiff export --new v2.0 --old v1.0 --format csv -o ./output_reports/diff_report.csv

# 导出 JSON 格式
python -m docdiff export --new v2.0 --old v1.0 --format json -o ./output_reports/diff_report.json

# 筛选后导出（仅高影响、待审阅）
python -m docdiff export --new v2.0 --old v1.0 --format markdown \
    --impact high --status pending \
    -o ./output_reports/high_pending.md
```

### 12. 导出审阅进度报告

```bash
# 按批次导出 Markdown 格式进度报告
python -m docdiff progress 1 --format markdown -o ./output_reports/progress_batch1.md

# 导出 CSV 格式进度报告
python -m docdiff progress 1 --format csv -o ./output_reports/progress_batch1.csv

# 导出 JSON 格式进度报告
python -m docdiff progress 1 --format json -o ./output_reports/progress_batch1.json

# 不指定批次，导出所有批次的总体进度
python -m docdiff progress --all --format markdown -o ./output_reports/overall_progress.md
```

## 完整工作流示例

```bash
# 1. 初始化
python -m docdiff init --force

# 2. 导入旧版
python -m docdiff import ./examples/v1_old --name v1.0 --desc "初始版本"

# 3. 导入新版并自动对比
python -m docdiff import ./examples/v2_new --name v2.0 --desc "迭代版本" --base v1.0

# 4. 查看差异概览
python -m docdiff diff --new v2.0 --old v1.0

# 5. 创建审阅批次
python -m docdiff batch create --name "v2.0 正式审阅" \
    --new v2.0 --old v1.0 \
    --owner 项目负责人 \
    --deadline 2024-02-15 \
    --target-rate 0.9 \
    --status active

# 6. 按目录分配差异到批次
python -m docdiff batch assign 1 --directory api/ --new v2.0 --old v1.0
python -m docdiff batch assign 1 --directory deployment/ --new v2.0 --old v1.0

# 7. 查看风险分析
python -m docdiff quality analyze --new v2.0 --old v1.0
python -m docdiff quality high-risk --batch 1

# 8. 分配负责人并开始审阅
python -m docdiff review 1 2 3 --impact high --assignee 张三 --status reviewing
python -m docdiff review 4 5 --impact medium --assignee 李四 --status reviewing

# 9. 查看批次进度
python -m docdiff batch stats 1

# 10. 导出差异报告
python -m docdiff export --new v2.0 --old v1.0 --format markdown -o ./output_reports/diff_report.md
python -m docdiff export --new v2.0 --old v1.0 --format csv -o ./output_reports/diff_report.csv
python -m docdiff export --new v2.0 --old v1.0 --format json -o ./output_reports/diff_report.json

# 11. 导出进度报告
python -m docdiff progress 1 --format markdown -o ./output_reports/progress.md
python -m docdiff progress 1 --format csv -o ./output_reports/progress.csv
python -m docdiff progress 1 --format json -o ./output_reports/progress.json
```

## 验证脚本

运行综合验证脚本，覆盖所有核心功能：

```bash
python scripts/validate.py
```

验证内容包括：
- 数据库初始化和版本导入
- 版本对比和差异识别（新增/删除/移动/改写/标题层级变化）
- 审阅状态更新（影响等级/负责人/状态/意见）
- 多维度筛选查询
- 三种格式报告导出
- 审阅批次创建和分配
- 差异质量分析和风险优先级计算
- 高风险差异筛选
- 审阅进度报告三种格式导出

## 项目结构

```
docdiff/
├── __init__.py
├── __main__.py      # 命令行入口
├── cli.py           # CLI 命令定义
├── db.py            # 数据库层（SQLite）
├── diff.py          # 差异分析逻辑
├── review.py        # 审阅管理
├── batch.py         # 审阅批次管理
├── quality.py       # 差异质量分析
├── progress.py      # 进度报告
├── filter.py        # 筛选模块
├── export.py        # 报告导出模块
├── indexer.py       # 文档索引器
└── parser.py        # 文档解析器
examples/
├── v1_old/          # 旧版文档示例
└── v2_new/          # 新版文档示例
scripts/
├── init_samples.py  # 初始化示例数据
└── validate.py      # 综合验证脚本
output_reports/      # 报告输出目录
test_run/           # 测试运行目录
requirements.txt    # 依赖清单
docdiff.db          # SQLite 数据库
```

## 差异类型说明

| 类型 | 说明 |
|------|------|
| added | 新增的段落 |
| deleted | 删除的段落 |
| modified | 内容被修改的段落（位置不变，内容变化） |
| moved | 位置发生变化的段落（同文件内移动或跨文件移动） |
| level_changed | 标题层级发生变化的段落 |

## 风险优先级计算维度

1. **差异类型权重**：deleted > modified > level_changed > added > moved
2. **文档目录权重**：核心目录（api/、deployment/）权重更高
3. **标题层级变化**：层级变化越大风险越高
4. **内容长度变化比例**：变化比例越大风险越高
5. **跨文件移动**：跨文件移动风险高于同文件移动
6. **缺少负责人**：未分配负责人的差异风险更高

## License

MIT
