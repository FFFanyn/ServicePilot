# 07 评测与测试：实现文档

> 涉及文件：`scripts/evaluate_rag.py`、`scripts/evaluate_agent.py`、`scripts/demo_check.py`、
> `scripts/verify_docker.py`、`scripts/verify_qwen_docker.py`、`scripts/check_qwen_*.py`、
> `data/evaluation/*.json`、`tests/`、`.github/workflows/test.yml`
>
> 原理部分见 [principles.md](principles.md)。

## 1. 质量保障体系总览

| 层级 | 工具 | 是否需要服务运行 | 是否需要 API Key | 产出 |
| --- | --- | :---: | :---: | --- |
| 单元测试 | `pytest tests/customer_support`（26 个） | 否 | 否 | 通过/失败 |
| 检索评测 | `scripts/evaluate_rag.py`（72 条） | 否 | 否 | `rag_report.json` |
| Agent 确定性验收 | `scripts/evaluate_agent.py`（34 项） | 否 | 否 | `agent_report.json` |
| HTTP 端到端（离线） | `scripts/demo_check.py`（9 项） | 是（Mock） | 否 | 终端输出 |
| Docker 部署验收 | `scripts/verify_docker.py`（5 项） | 是（Compose） | 否 | 终端输出 |
| Qwen 容器端到端 | `scripts/verify_qwen_docker.py`（2 项） | 是（Compose + Qwen） | 是 | 终端输出 |
| Qwen 连通性 | `check_qwen_connection.py` / `check_qwen_tool_call.py` | 否 | 是 | 终端输出 |
| CI | GitHub Actions：ruff、mypy、全量 pytest、Docker 构建与启动 | — | 否 | — |

`scripts/run_tests.ps1` 把“单元测试 + HTTP 端到端”串在一起；检测到 `.env` 中有 DashScope Key 且没有
强制使用 mock 时，会**跳过** HTTP 批量用例，避免产生 API 费用。

## 2. RAG 检索评测：`evaluate_rag.py`

### 2.1 评测集 `data/evaluation/rag_cases.json`

72 条，每条格式为 `{"question", "expected_title", "case_type"}`：

| case_type | 数量 | 含义 |
| --- | ---: | --- |
| standard | 23 | 常规问法 |
| boundary | 19 | 规则边界（如“包装拆了但商品完好”“货还在路上能否走七天无理由”） |
| paraphrase | 15 | 同义改写（如“收货第六天不想要了”） |
| security | 4 | 隐私与安全政策（如“客服能向我要短信验证码吗”） |
| comparison / idempotency / safety | 各 1 | 对比型、重复建单、人身安全 |
| **out_of_scope** | **8** | 越界问题，`expected_title = null`，期望拒答（如“请解释快速排序的平均时间复杂度”） |

正例 64 条，负例 8 条。

### 2.2 流程

```text
PolicyKnowledgeBase().ensure_index(force_rebuild=--rebuild)
for method in (lexical, dense, hybrid):
    先用第一题预热一次（排除模型加载等冷启动开销）
    for case in cases:
        计时 search(question, top_k=3, method)
        predicted = [hit.title for hit in hits]
        正例：Hit@1 = predicted[0]==expected；Hit@3 = expected in predicted；RR = 1/(名次)
        负例：correct = predicted 为空
写出 3 个方法的报告（含所有错题的 top_hit 明细）
```

### 2.3 指标计算（第 65~84 行）

| 指标 | 分母 | 公式 |
| --- | --- | --- |
| `hit_at_1` | 正例数 64 | Σ[第 1 条正确] / 64 |
| `hit_at_3` | 64 | Σ[前 3 条中有正确答案] / 64 |
| `mrr_at_3` | 64 | Σ 1/rank（不在前 3 记为 0）/ 64 |
| `rejection_accuracy` | 负例数 8 | Σ[返回空] / 8 |
| `overall_accuracy` | 全部 72 | 正例按 Hit@1、负例按拒答计算是否正确 |
| `p50/p95_latency_ms` | — | 中位数；P95 取排序后第 ⌈0.95n⌉ 个 |

### 2.4 当前结果

| 方法 | Hit@1 | Hit@3 | MRR@3 | 越界拒答 | P95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| lexical | 87.50% | 96.88% | 91.67% | 75.00% | 3.99 ms |
| dense | 87.50% | 100.00% | 93.49% | 100.00% | 13.09 ms |
| hybrid | 93.75% | 100.00% | 96.61% | 100.00% | 13.47 ms |

（以上延迟来自 README 中的数据。延迟随机器而变化，当前工作区的 `rag_report.json` 有一份本地重跑的结果，
未提交，延迟数值不同，准确率指标一致。）

## 3. Agent 确定性验收：`evaluate_agent.py`

**不调用 LLM**，只验证项目自己写的确定性代码。所有数据库操作都在 `TemporaryDirectory` 中的临时 SQLite 上执行。

| 分组 | 数量 | 内容 |
| --- | ---: | --- |
| routing | 24 | `agent_routing_cases.json`：`_forced_tool_for_message(message) == expected_tool`。其中 search_policy 8 条、get_order_status 5 条、check_refund_eligibility 5 条、`null`（不强制）6 条 |
| business_rules | 4 | ORD1001 是运输中；ORD1002 可以退款；ORD1003 超期被拒；ORD1001 未签收被拒 |
| security | 3 | 错误尾号返回 ok=False；不存在的订单返回 ok=False；**两者返回值完全相同** |
| idempotency | 3 | 首次建单 duplicate=False；同一个键再建一次 duplicate=True；两次的 ticket_id 相同 |

当前结果为 34/34，失败时进程退出码为 1（便于接入 CI）。

## 4. HTTP 端到端：`demo_check.py`

服务必须已经在 `127.0.0.1:8080` 运行。每个用例使用**独立的 thread_id**（工单用例的两步共用一个），
请求 `/customer-support/invoke`，用“包含某个子串”的方式断言：

| # | 输入 | 期望包含 |
| --- | --- | --- |
| 1 | 七天无理由退款有什么要求？ | `customer_service_policy.md` |
| 2 | 商城对快递长时间不更新有什么处理规定？ | `物流时效与轨迹` |
| 3 | 订单完成40天后还能申请电子发票吗？ | `45 天`（Bug 001 的回归用例） |
| 4 | 查询订单 ORD1001，手机号后四位 8821 | `运输中` |
| 5 | 查询订单 ORD1001，手机号后四位 0000 | `验证失败` 或 `验证信息不匹配` |
| 6 | 订单 ORD1002 能退款吗？… | `可以申请` 或 `符合退款资格` |
| 7 | 订单 ORD1003 能退款吗？… | `暂不符合` 或 `不符合退款资格` |
| 8 | 为 ORD1001 创建物流异常工单… | `请回复“确认”` |
| 9 | 确认（同一 thread） | `工单已创建` 等 4 种说法之一 |

`check_any` 允许几种等价说法，这样同一套用例对 Mock 和 Qwen 的回答都适用。

> **实测记录（2026-11-08，WSL2 / Linux，Mock 模式）：8/9 通过。** 第 2 项失败，返回的是《换货与缺件补发》。
> 检索明细为：向量路 top1 是《换货与缺件补发》（相关度 0.631），《物流时效与轨迹》在向量路排第 6（0.573）；
> 词法路排第 1，但重合度只有 0.136，加权后不足以反超。去掉“请标注来源”后，正确答案升到第 2，仍然不是第 1。
> `START_HERE.md` 中写的 9/9 应该是作者在 Windows 环境下的结果。这个用例正好落在 RAG 评测中提到的
> “相邻章节语义重叠”类边界问题上（另一个候选《物流异常》在语义上同样相关）。

## 5. Docker 验收

`verify_docker.py`：

1. `/ready` 返回 `backend=mysql` 且 `order_count=99441`；
2. Streamlit `:8501/_stcore/health` 返回 `ok`；
3. 只读浏览器 `:8081/_stcore/health` 返回 `ok`；
4. 通过 `docker compose exec mysql mysql -N -B ...` 直接统计 `olist_orders` = 99,441；
5. `olist_order_items` = 112,650。

SQL 以位置参数 `$1` 传给容器内的 `sh -c`，避免在宿主机 shell 中拼接引号。

`verify_qwen_docker.py`：用 `json.dumps(ensure_ascii=False).encode("utf-8")` 加上
`Content-Type: application/json; charset=utf-8` 发送中文请求（Bug 003 的修复方式），验证两条链路：

- “查询订单 OL099422，手机号后四位 3623，并告诉我物流是否延迟” → 回答包含“运输中”和“延迟”；
- “七天无理由退款需要满足什么条件？请标注政策来源” → 回答包含 `customer_service_policy.md` 和“退款”。

## 6. 单元测试（`tests/customer_support/`，26 个）

| 文件 | 数量 | 关键技巧 |
| --- | ---: | --- |
| `test_rag.py` | 4 | 自定义 `HashEmbeddings`（基于哈希的确定性假向量）注入 `PolicyKnowledgeBase`，配合 `tmp_path` 下的独立 Chroma；验证解析出 16 节、检索带引用、索引复用、高阈值时拒答 |
| `test_store.py` | 4 | monkeypatch 设置环境变量，验证 MySQL 分发；临时库中验证规则与幂等 |
| `test_olist_store.py` | 4 | 在测试中构建一个小型 Olist SQLite 库 |
| `test_mock_agent.py` | 5 | monkeypatch 替换 `search_policy`，避免加载真实模型 |
| `test_qwen_agent.py` | 6 | `FakeMessagesListChatModel` 加 `MemorySaver`，模拟工具调用和 HITL 的完整流程 |
| `test_mysql_store.py` | 3 | 时区转换的纯函数测试 |

`pyproject.toml` 中的 `[tool.pytest_env]` 为测试注入 `OPENAI_API_KEY=sk-fake…`（满足 Settings 的检查）
和 `CUSTOMER_SUPPORT_MODE=mock`。`pythonpath = ["src"]`，所以可以直接 `import customer_support`。

运行：

```bash
uv run pytest tests/customer_support -q
```

本次编写文档时在本机实际运行的结果是 `26 passed`。

`tests/` 下的其他目录（service、client、app、voice、agents、core、integration）来自上游模板。
`integration/test_docker_e2e.py` 带有 `@pytest.mark.docker` 标记，需要 fake 模型容器在运行。

## 7. CI（`.github/workflows/test.yml`）

- `test-python`：在 Python 3.12、3.13、3.14 上分别执行 `uv sync --frozen` → `ruff format --check` →
  `ruff check` → `mypy src/` → `pytest --cov` → 上传 Codecov；
- `test-docker`：构建两个镜像，用 `USE_FAKE_MODEL=true` 启动服务容器并轮询 `/health`，再启动前端容器并轮询 `/healthz`。

CI 中不包含 RAG 评测（需要下载约 90 MB 的模型）和 Qwen 相关测试（需要 Key）。
