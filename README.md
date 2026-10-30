# 小红书开发实习面经题库整理

将已采集的 Agent、后端、通用面经问题整理为统一题库。当前交付是确定性预处理、详细整理规则和供用户自行交给 DeepSeek 的执行提示词；尚未运行全量语义拆题和去重。

## 文件入口

| 路径 | 内容 |
|---|---|
| `data/raw/` | 三个原始 JSON，保持不变 |
| `data/prepared/batches/` | 28 份按完整原帖组织的模型阅读材料 |
| `data/prepared/README.md` | 输入文件、编号与索引说明 |
| `data/prepared/manifest.json` | 原始哈希、规模、输入指纹和生成物哈希 |
| `data/prepared-audit.json` | 本次预处理结构与来源覆盖校验结果 |
| `docs/整理规则.md` | 拆题、合并、场景、分类、来源与验收规则 |
| `docs/DeepSeek交接提示词.md` | 可直接交给 DeepSeek 的完整执行任务 |
| `scripts/prepare_model_input.py` | 仅使用 Python 标准库的预处理脚本 |
| `scripts/audit_question_bank.py` | 输入完整性及后续题库结构校验 |
| `scripts/test_pipeline.py` | 数据保留与覆盖校验的回归测试 |

## 当前已核实的规模

| 来源 | 面经片段 | theory | coding | 项目问题 |
|---|---:|---:|---:|---:|
| agent | 372 | 2,004 | 0 | 1,837 |
| backend | 402 | 2,737 | 0 | 915 |
| general | 393 | 1,005 | 452 | 39 |
| 合计 | 1,167 | 5,746 | 452 | 2,791 |

跨文件有 550 个独立 post_id；原始问题记录共 8,989 条，项目片段 542 个，显式追问关联 1,008 条。这是拆题前规模，不是去重后题数。没有回到小红书核验真实性、采集完整性或第三阶段数量达标情况。

## 使用方法

已有预处理结果可以直接使用。重新生成时运行：

```sh
python3 scripts/prepare_model_input.py
python3 scripts/audit_question_bank.py --report data/prepared-audit.json
python3 -m unittest discover -s scripts -p 'test_*.py' -v
```

脚本默认从项目内 `data/raw/` 读取并生成 `data/prepared/`。可通过 `--input-dir`、`--output-dir`、`--target-chars` 指定其他输入、生成目录和每批目标字符数。字符数不是 token 数；同一原帖不会为凑批量而被切开。当前目标为每批 30,000 字符，材料头和完整原帖边界可能使实际长度略高。

生成目录可重建，重新生成会替换其内容；脚本拒绝覆盖没有自身标记的非空目录。不要把人工语义结果放进该目录。输入哈希变化时，旧中间结果需要重新核对，不能直接混用。

下一步由用户自行运行 DeepSeek：复制 `docs/DeepSeek交接提示词.md` 的全文，并让它能访问本目录。完整材料约 28 份，应通过文件逐批读取，不需要一次把所有材料贴入聊天。

预定的中间目录为 `data/work/`，最终交付目录为 `output/`；它们将在 DeepSeek 实际执行后产生。目前没有把预处理材料当作已经去重的题库。
