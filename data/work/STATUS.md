# 进度状态

**全量整理已完成。**

- 输入指纹：`acec94aedacc3c89c04c8e34169650b186acd020ca58c69228356dd6127169e6`
- 原始记录：8,989 / 8,989
- 原子题：9,311
- 标准题：8,740
- 合并组：229（800 道原子题）
- `non_question`：0
- `source_only`：35
- 最终审计：`pass`，0 errors

交付物在 `output/`；语义复核记录在 `data/work/global_review.md`；整理报告在 `output/整理报告.md`；阶段一过程总结在 `docs/阶段一总结.md`。

复现：

```sh
python3 scripts/apply_merges.py
python3 scripts/build_bank.py
python3 scripts/render_bank.py --split
python3 scripts/audit_question_bank.py \
  --atoms data/work/atomic_questions.jsonl \
  --decisions data/work/raw_decisions.jsonl \
  --bank output/question_bank.json \
  --write-mapping output/source_mapping.jsonl \
  --report output/audit.json
```
