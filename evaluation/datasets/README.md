# 固定评测集目录

现有评测记录按文件路径和 SHA-256 校验输入。下列数据保留原始路径，新增数据集放在本目录，独立版本使用独立文件名。

| 评测集 | 评测入口 |
| --- | --- |
| [多意图 100 条](../multi_100.json) | [双版本对照](../benchmarks/benchmark_multi.py) |
| [多意图专项](../multi_live_cases.json) | [真实模型](../benchmarks/evaluate_multi_live.py) |
| [业务路由](../agent_routing_cases.json) | [业务验收](../benchmarks/evaluate_agent.py) |
| [知识检索](../rag_cases.json) | [检索](../benchmarks/evaluate_rag.py) |
| [证据判断](../evidence_cases.json) | [证据评测](../benchmarks/evaluate_evidence.py) |
| [语义缓存](../semantic_cache_pairs.json) | [缓存评测](../benchmarks/evaluate_semantic_cache.py) |
