# 05 前端与客户端：原理文档

> 实现细节见 [implementation.md](implementation.md)。

## 1. 为什么选择 Streamlit

Streamlit 用纯 Python 写 Web 界面，`st.chat_message`、`st.chat_input`、`st.status` 等组件很适合快速搭建
聊天类 AI 应用原型。对“以后端和 Agent 为重点”的项目来说，可以把前端开发量降到最低。

代价是交互模型比较特殊（见下一节），也不适合高并发的正式产品。正式产品通常会使用 React 等框架，
直接对接同一套 `/stream` 接口。

## 2. Streamlit 的“重跑”执行模型

```text
用户任何操作（输入、点击、切换） → 整个脚本从第一行重新执行 → 重新绘制整个页面
```

由此带来的设计约束：

| 约束 | 本项目的应对 |
| --- | --- |
| 普通变量每次都会重置 | 消息、thread_id、client、反馈状态都存放在 `st.session_state` 中 |
| 重复创建昂贵对象 | `AgentClient` 只在 session_state 中没有时才创建 |
| 流式渲染后页面上残留临时容器 | 发送完成后调用 `st.rerun()`，用干净的状态重新绘制一次 |
| 重复请求后端 | 只读浏览器使用 `@st.cache_data(ttl=10)` 缓存 API 结果 |

## 3. 前端的会话模型：URL 即状态

`thread_id` 和 `user_id` 会写入 URL 查询参数，于是：

- 刷新页面不会丢失对话（从 URL 读取 `thread_id`，再调用 `/history` 恢复）；
- 复制链接就能分享或恢复对话；
- 前端本身**不保存任何持久数据**，真实的状态都在后端的 Checkpoint 中。

这是一种“**前端无状态、后端持有会话**”的设计。安全上需要注意：拿到 thread_id 的人就能读取该会话的历史，
本项目没有把 thread_id 与身份进行绑定。

## 4. 流式渲染：Token 与完整消息的合并

后端会推送两类事件：零散的 `token`，以及节点完成时的完整 `message`。前端的处理策略是：

```text
收到 token   → 追加到占位符（用户看到打字机效果）
收到 message → 用完整内容替换占位符（以完整消息为准，防止 Token 丢失或乱序造成显示错误）
```

完整消息中还包含 `tool_calls`、`tool_call_id`、`run_id` 等结构化信息，这些是 Token 流里没有的。

## 5. 工具调用的可视化

对每个 tool call 创建一个 `st.status` 折叠框，显示 Input（参数），再用 `tool_call_id` 找到对应的
ToolMessage，填入 Output。这样做有两个价值：

1. **透明**：用户（和面试官）能直观看到 Agent 调用了哪个工具、传了什么参数、拿到什么结果，
   便于判断回答是否有依据；
2. **调试**：一眼就能看出路由是否正确、参数是否抽取正确。

Mock Agent 不产生 tool_calls，所以界面上只有最终文本。这也是两种模式在界面上的明显区别。

## 6. 渲染逻辑中的“隐含假设”问题

原代码隐含了一个假设：**AI tool call 之后紧跟的一定是对应的 ToolMessage**。HITL 打破了这个假设：

```text
正常：     AI(tool_calls) → Tool(result) → AI(answer)
HITL 第 1 轮：AI(tool_calls) → AI(审批提示)                 ← 没有 ToolMessage
HITL 第 2 轮：Tool(result) → AI(answer)                    ← 没有前置的 tool call
```

修复思路是**“预读一条，读错了就放回”**（pending_msg，类似解析器中的 lookahead/unread），
同时让孤立的 ToolMessage 也能被渲染。这和服务层的 Bug 002 是同一类问题：引入新的交互模式（中断）之后，
所有对“消息顺序”的假设都需要重新检查。

## 7. 只读浏览器的最小权限设计

学习和演示时需要“看看数据库里有什么”，但直接开放数据库端口和账号存在风险。本项目的做法是：

```text
浏览器 ──HTTP──▶ FastAPI /database/* ──白名单 + 只读 SELECT + 分页上限──▶ MySQL
```

- 前端不持有数据库密码；
- 后端只暴露“列出表”和“分页读取表”两种能力，不接受任意 SQL；
- 表名经过白名单校验，单页最多 100 行，防止一次拉取全表。

这是**最小权限原则**的体现：只提供完成任务所需的最小能力。需要注意的是，这些接口本身没有鉴权
（见总览第 10 节），目前依靠“只绑定 127.0.0.1”来限制访问范围。

## 8. 前后端分离的部署收益

前端镜像只安装 `client` 依赖组（httpx、pydantic、streamlit 等），不包含 LangChain、模型 SDK、
数据库驱动。这样做的好处是：

- 镜像更小，构建更快；
- 攻击面更小：前端容器即使被攻破，也拿不到 API Key 和数据库凭据；
- 前后端可以分别扩容和更新（Compose 的 `develop.watch` 也按目录分别同步）。
