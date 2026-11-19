# 01 政策知识库 RAG：实现文档

> 涉及文件：`src/customer_support/policy.py`、`src/customer_support/rag.py`、
> `data/policies/customer_service_policy.md`、运行期产物 `data/chroma/`、`data/models/`
>
> 原理部分见 [principles.md](principles.md)。

## 1. 模块职责

把一份 Markdown 政策文档变成可检索的知识库，对外只提供一个函数：

```python
search_policy(query: str) -> dict   # policy.py:52
```

返回最相关的政策章节（标题、原文、来源、分数）以及前 2 条候选；找不到足够相关的内容时，返回
“未检索到相关政策，建议转人工客服处理”。

## 2. 数据处理流水线

```mermaid
flowchart LR
    MD["customer_service_policy.md<br/>16 个 ## 章节"] -->|load_policy_sections| SEC["PolicySection × 16"]
    SEC -->|split_section<br/>220 字窗口 / 40 字重叠| DOC["Document × 16<br/>(每节都短于 220 字，所以 1 节 1 片)"]
    DOC -->|FastEmbedChineseEmbeddings<br/>passage_embed| VEC["512 维向量"]
    VEC --> CH[("Chroma collection<br/>customer_service_policy<br/>cosine")]
    DOC --> MEM["self._chunks<br/>（内存中，供词法检索）"]
    Q["用户问题"] -->|query_embed| QV["查询向量"]
    QV --> CH
    Q -->|_search_units| LEX["二元组集合"]
    CH --> FUSE["search(): 融合打分 + 阈值过滤"]
    MEM --> FUSE
    LEX --> FUSE
    FUSE --> OUT["top_k 条结果"]
```

## 3. 知识源：`data/policies/customer_service_policy.md`

- 一级标题是“星河商城客服业务政策”，下面有 **16 个 `##` 二级章节**：七天无理由退款、特殊商品退换限制、
  退款到账时效、换货与缺件补发、订单取消、物流时效与轨迹、物流异常、收货地址修改、商品保修、
  维修申请与进度、发票服务、支付与重复扣款、优惠券与促销、账户与隐私、客服升级与工单、投诉与服务时效。
- 每节一段 100~200 字的规则文本。**章节标题就是评测时的“标准答案”**（`rag_cases.json` 里的
  `expected_title`）。
- 当前 `data/chroma/manifest.json` 记录 `chunk_count: 16`，说明每节正好切成一片。

## 4. `policy.py`：解析与对外入口

### 4.1 `PolicySection`（第 12 行）

不可变 dataclass：`title`、`content`、`source`（文件路径，用于引用）。

### 4.2 `load_policy_sections(path)`（第 21 行）

逐行扫描：

- 遇到 `## ` 开头的行：把上一节收尾存入列表，开启新节；
- 其他行：只有在已经进入某节后才收集（所以 `#` 一级标题和引言 `>` 会被丢弃）；
- 文件结束时把最后一节收尾。

### 4.3 `search_policy(query)`（第 52 行）

```python
hits = get_policy_knowledge_base().search(query, top_k=2, method="hybrid")
```

- **延迟导入** `customer_support.rag`：只解析文档的场景（例如单测）不需要加载 Chroma 和 ONNX 模型。
- 无结果时返回固定的“未检索到相关政策”结构，`score=0.0`、`references=[]`。
- 有结果时返回 `hits[0]` 的字段，再附上全部 `references`。

## 5. `rag.py`：核心实现

### 5.1 常量（第 18~20 行）

| 常量 | 值 | 作用 |
| --- | --- | --- |
| `DEFAULT_MODEL` | `BAAI/bge-small-zh-v1.5` | 中文向量模型 |
| `DEFAULT_CHROMA_PATH` | `data/chroma` | 向量库持久化目录 |
| `COLLECTION_NAME` | `customer_service_policy` | Chroma 集合名 |

### 5.2 `FastEmbedChineseEmbeddings`（第 23 行）

实现 LangChain 的 `Embeddings` 接口，内部用 `fastembed.TextEmbedding`（ONNX 推理，CPU 即可）。

- `_load_model()`：**懒加载**，第一次真正需要向量时才下载/加载模型（约 90 MB，缓存到 `data/models`）。
- `embed_documents(texts)` → `passage_embed(...)`：给知识库切片编码。
- `embed_query(text)` → `query_embed(...)`：给用户问题编码。

文档和查询使用不同方法，这是 BGE 模型的约定，原理见 [principles.md §3](principles.md#3-bge-向量模型与查询文档非对称编码)。

### 5.3 `split_section(section, chunk_size=220, overlap=40)`（第 61 行）

滑动窗口切片，并尽量在句末断开：

1. 窗口末尾 `end = start + 220`；
2. 如果还没到文本末尾，就在 `[start + 110, end)` 区间里找最后一个 `。！？；\n`，在它之后断开；
3. 生成 `chunk_id = sha1(source:title:index:text)[:16]`，作为 Chroma 的文档 ID；
4. 下一窗口从 `end - 40` 开始，留出 40 字重叠。

每个 `Document.metadata` 带上 `chunk_id`、`title`、`source`、`chunk_index`，用于去重、引用和评测。

### 5.4 词法检索：`_search_units` 与 `_lexical_score`（第 113、122 行）

```python
normalized = re.sub(r"\s+", "", text.lower())
chinese = 只保留汉字
units = {连续两个汉字的所有组合} ∪ {英文/数字 token}
score = |查询单元 ∩ 文档单元| / |查询单元|
```

例如“七天无理由”会生成 {七天, 天无, 无理, 理由}。文档侧是“标题 + 正文”合在一起计算的，所以命中标题
的词也会加分。分数含义是：**查询里有多大比例的二元组在文档中出现过**（取值 0~1）。

### 5.5 `PolicyKnowledgeBase`（第 131 行）

构造参数：

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `policy_path` | `POLICY_PATH` | 知识源文件 |
| `persist_directory` | `data/chroma` | 向量库目录 |
| `embedding` | `FastEmbedChineseEmbeddings()` | 可注入假实现，单测就是这么做的 |
| `relevance_threshold` | `0.50` | 向量相关度拒答阈值 |

#### `ensure_index(force_rebuild=False)`（第 171 行）：增量建库

```mermaid
flowchart TD
    A[读取并切片政策文件] --> B["计算指纹 SHA-256<br/>(政策全文 + 所有 chunk_id + 向量类名 + 模型名)"]
    B --> C{manifest.json 里的指纹相同<br/>且 Chroma 中的条数 == 切片数？}
    C -- 是 --> E[直接复用]
    C -- 否 / force_rebuild --> D["delete_collection → 新建集合<br/>add_documents(ids=chunk_id)<br/>写 manifest.json"]
    D --> E
    E --> F["self._chunks = chunks（供词法检索）"]
```

所以修改政策文档或换模型后，下次检索会自动重建；内容不变时直接复用，不会重复计算向量。

#### `_dense_ranking(query, limit)`（第 204 行）

调用 `Chroma.similarity_search_with_relevance_scores(query, k=limit)`，返回 `(Document, relevance)`。
集合创建时指定了 `hnsw:space = cosine`，LangChain 会把余弦距离换算成 `relevance = 1 - distance`。

#### `_lexical_ranking(query)`（第 209 行）

对内存中**全部切片**计算 `_lexical_score`，然后降序排列（16 片，暴力计算成本可以忽略）。

#### `search(query, top_k=3, method="hybrid", apply_relevance_threshold=True)`（第 215 行）

这是整个模块最关键的函数，分 5 步：

**① 准备**

```python
if not query.strip(): return []
self.ensure_index()
fetch_k = min(max(top_k * 3, 5), len(chunks))   # 多召回一些候选再融合
```

**② 向量路打分**（`method` 为 dense 或 hybrid 时）

```python
scores[id] += 1 / (10 + rank)        # rank 从 1 开始
dense_relevance[id] = relevance      # 保留原始相关度，供阈值使用
```

**③ 词法路打分**（`method` 为 lexical 或 hybrid 时）

```python
if lexical_score <= 0: continue                       # 完全不重合的不计入
lexical_weight = 1.0                    if method == "lexical"
               = min(1.0, lexical_score * 2) if method == "hybrid"
scores[id] += lexical_weight / (10 + rank)
```

混合模式下，词法路的贡献按重合度打折：重合度达到 0.5 才拿满权重。代码注释给出的理由是，偶然重合的
一个常见二元组（例如“处理”）不应压过一个强语义匹配。

**④ 排序与拒答过滤**（仅 dense / hybrid 模式）

```python
保留条件：dense_relevance >= 0.50  或  lexical_score >= 0.30
```

也就是说，候选必须**语义足够近**或者**字面重合足够多**，否则丢弃。所有候选都被过滤掉时返回空列表，
上层据此拒答。纯 `lexical` 模式不走这一步，只依靠“重合度大于 0”过滤，因此它的越界拒答率最低
（75%，见 07 模块）。

**⑤ 截断与输出**：取前 `top_k`，每条结果包含以下字段（数值仅为示意）：

```json
{
  "title": "七天无理由退款",
  "content": "标准商品自签收次日起 7 个自然日内……",
  "source": "data/policies/customer_service_policy.md",
  "chunk_id": "a1b2c3…",
  "score": 0.1818,              // 融合分
  "dense_rank": 1, "dense_relevance": 0.7312,
  "lexical_rank": 1, "lexical_score": 0.6
}
```

`dense_*` 和 `lexical_*` 两组字段保留下来用于**可解释性和误差分析**，评测报告里的 `top_hit` 就是它。

### 5.6 `get_policy_knowledge_base()`（第 287 行）

`@lru_cache(maxsize=1)` 实现进程内单例：模型、Chroma 客户端在整个服务进程里只初始化一次。

## 6. 调用方

| 调用方 | 方式 |
| --- | --- |
| `customer_support/tools.py` 的 `search_policy` 工具 | Qwen Agent 通过 Function Calling 调用 |
| `agents/customer_support_mock.py` | 关键词命中后直接调用 `search_policy(text)` 并格式化成 Markdown |
| `scripts/evaluate_rag.py` | 直接实例化 `PolicyKnowledgeBase`，三种 `method` 各跑一遍 |
| `tests/customer_support/test_rag.py` | 注入假 Embedding，验证解析、引用、索引复用和拒答 |

## 7. 运行期产物

| 路径 | 内容 | 是否入 Git |
| --- | --- | --- |
| `data/models/` | fastembed 下载的 ONNX 模型 | 否 |
| `data/chroma/chroma.sqlite3` + UUID 目录 | Chroma 持久化数据（HNSW 索引） | 否 |
| `data/chroma/manifest.json` | 指纹、切片数、模型名 | 否 |

Docker 中这两个目录分别挂载到命名卷 `embedding_models` 和 `rag_chroma`，容器重建后也不需要重新下载模型。

## 8. 如何修改与扩展

- **修改政策**：直接编辑 Markdown，保持 `## 标题` 结构即可，下次检索会自动重建索引。
  如果改了标题，记得同步修改 `data/evaluation/rag_cases.json` 中的 `expected_title`。
- **调整阈值**：`PolicyKnowledgeBase(relevance_threshold=...)` 以及 `search()` 中硬编码的词法阈值
  `0.30`。改完运行 `scripts/evaluate_rag.py`，观察 Hit@1 和越界拒答率之间的取舍。
- **换模型**：修改 `DEFAULT_MODEL`。由于指纹包含模型名，索引会自动重建。
- **多文档**：目前 `POLICY_PATH` 只有一个文件。扩展时需要让 `load_policy_chunks` 遍历目录，
  并在指纹中包含所有文件的内容。
