from langchain_core.tools import tool

import tools


@tool("search_policy")
def search_policy_tool(query: str) -> dict:
    """Search the ecommerce refund, shipping, warranty, and invoice policies."""
    return tools.search_policy(query)
