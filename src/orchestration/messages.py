import asyncio

from langchain.agents.middleware import ModelResponse
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from domain.order.credentials import matches_credentials

PLAN_KEY = "support_task_plan"
PREFIX = "call_multi_"


def user_provided_order_credentials(messages, order_id: object, phone_last4: object) -> bool:
    user_texts = [
        message.content
        for message in messages
        if isinstance(message, HumanMessage) and isinstance(message.content, str)
    ]
    return matches_credentials(user_texts, order_id, phone_last4)


async def structured(model, schema, prompt, text):
    bound = model.bind_tools([schema], tool_choice=schema.__name__)
    async with asyncio.timeout(45):
        response = await bound.ainvoke(
            [SystemMessage(content=prompt), HumanMessage(content=text)],
            config={"tags": ["skip_stream", "nostream"]},
        )
    if len(response.tool_calls) != 1 or response.tool_calls[0]["name"] != schema.__name__:
        raise ValueError("结构化模型响应无效")
    return schema.model_validate(response.tool_calls[0]["args"])


def reply(content="", calls=None, **metadata):
    return ModelResponse(
        result=[AIMessage(content=content, tool_calls=calls or [], additional_kwargs=metadata)]
    )
