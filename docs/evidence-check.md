# 政策证据充分性判断（实验功能）

默认启用。`search_policy` 对检索到的政策片段调用 DeepSeek 进行证据判断，并返回 `sufficient`、`partial`、`insufficient` 或 `unavailable`；如需关闭，可配置 `RAG_EVIDENCE_CHECK_ENABLED=false`。没有候选时无需调用模型，直接标记证据不足。状态及证据编号会经过格式校验，判断失败时工具返回固定的不确定提示和空引用。

判断器会向 DeepSeek 发送用户当前问题和候选政策的标题、正文、来源及编号；不要用真实个人信息运行实验。每个非空候选请求会增加一次模型调用和相应时间及费用。证据判断只覆盖政策检索；订单查询仍需要业务工具。客服 Agent 最终回答仍由模型生成：提示词和工具结果不能保证它一定遵守证据结论，也不能替代最终回答的自动控制或评测。

离线检索审计（不调用 DeepSeek）：

```bash
python scripts/audit_evidence_dataset.py
```

真实判断器评测将样例问题和政策片段发送到 DeepSeek：

```bash
python scripts/evaluate_evidence.py --mode curated --report evaluation/evidence_report_curated.json
python scripts/evaluate_evidence.py --mode retrieval --report evaluation/evidence_report_retrieval.json
```

`curated` 对人工指定的片段进行判断；`retrieval` 使用实际检索的前两条片段。两者测试的问题与参考候选相同，但检索模式的漏召回可能使人工期望状态不再适用，因此须逐题分析。评测包含 API 不可用数量，不能把模拟测试或检索审计说成判断器准确率。当前 18 条样例由项目政策人工构造，仅供开发分析，不是独立测试集；尚未评测最终回答的无依据回答率。
