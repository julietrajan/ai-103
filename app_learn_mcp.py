"""Explore the anonymous Microsoft Learn remote MCP server.

Run: python -m streamlit run app_learn_mcp.py
Requires the existing streamlit and mcp dependencies and internet access.
No local server, Azure login, API key, or AI model is needed.
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import version
import json

from mcp import ClientSession, types
import streamlit as st

if int(version("mcp").split(".")[0]) >= 2:
    from mcp.client.streamable_http import streamable_http_client
else:
    from mcp.client.streamable_http import streamablehttp_client as streamable_http_client


ENDPOINT = "https://learn.microsoft.com/api/mcp"

EXAMPLES = {
    "microsoft_docs_search": {"query": "What is Azure Functions?"},
    "microsoft_docs_fetch": {
        "url": "https://learn.microsoft.com/en-us/azure/azure-functions/functions-overview"
    },
    "microsoft_code_sample_search": {
        "query": "Azure Functions HTTP trigger",
        "language": "python",
    },
}


async def exchange(tool_name: str | None = None, arguments: dict | None = None) -> dict:
    """Use the MCP SDK for initialization, discovery, and remote tool calls."""
    async with streamable_http_client(ENDPOINT) as streams:
        # SDK 1.x also yields a session-ID callback after the two streams.
        async with ClientSession(streams[0], streams[1]) as session:
            initialized = await session.initialize()
            if tool_name is None:
                tools = []
                cursor = None
                while True:
                    page = (await session.list_tools(
                        params=types.PaginatedRequestParams(cursor=cursor)
                    )).model_dump(
                        mode="json", by_alias=True
                    )
                    tools.extend(page["tools"])
                    cursor = page.get("nextCursor")
                    if not cursor:
                        break
                return {
                    "server": initialized.model_dump(mode="json", by_alias=True)["serverInfo"],
                    "tools": tools,
                }
            result = (await session.call_tool(tool_name, arguments or {})).model_dump(
                mode="json", by_alias=True
            )
            if result["isError"]:
                details = "\n".join(
                    block["text"] for block in result["content"] if block["type"] == "text"
                )
                raise RuntimeError(details or f"Remote tool {tool_name} failed.")
            return result


async def _bounded_exchange(tool_name: str | None, arguments: dict | None) -> dict:
    return await asyncio.wait_for(exchange(tool_name, arguments), timeout=90)


def run_exchange(tool_name: str | None = None, arguments: dict | None = None) -> dict:
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(lambda: asyncio.run(_bounded_exchange(tool_name, arguments))).result()


def main() -> None:
    st.set_page_config(page_title="Microsoft Learn - Remote MCP Explorer", layout="wide")
    st.title("Microsoft Learn - Remote MCP Explorer")
    st.caption("Live remote tools over Streamable HTTP. No AI model or authentication.")
    st.info(
        "Queries and documentation URLs are sent to Microsoft's public Learn MCP service. "
        "Use public topics only; do not enter secrets or private information."
    )

    with st.sidebar:
        st.header("Remote MCP connection")
        st.code(ENDPOINT, language="text")
        st.code("Streamlit\n  | MCP client\n  | HTTPS / Streamable HTTP\nMicrosoft Learn MCP server", language="text")
        st.caption("A fresh anonymous connection is opened and closed for each operation.")
        st.markdown("[Service documentation and terms](https://learn.microsoft.com/en-us/training/support/mcp)")
        refresh = st.button("Connect / refresh tools")
        if refresh or "learn_discovery" not in st.session_state:
            st.session_state.pop("learn_discovery", None)
            st.session_state.pop("learn_result", None)
            try:
                with st.spinner("Connecting to Microsoft Learn..."):
                    st.session_state["learn_discovery"] = run_exchange()
            except Exception as error:
                st.error("Remote discovery failed. Check internet access and try refreshing.")
                st.exception(error)
        discovery = st.session_state.get("learn_discovery")
        if discovery:
            st.success(f"Connected: {discovery['server']['name']}")
            st.metric("Discovered tools", len(discovery["tools"]))
            with st.expander("Discovery response: tools/list"):
                st.json(discovery)

    if not discovery:
        st.warning("Connect using the sidebar to discover the remote MCP tools.")
        return
    tools = {tool["name"]: tool for tool in discovery["tools"]}
    if not tools:
        st.warning("The remote server returned no tools. Refresh to try again.")
        return

    selected = st.selectbox("Remote tool", list(tools))
    tool = tools[selected]
    st.write(tool.get("description", ""))
    with st.expander("Discovered input schema"):
        st.json(tool["inputSchema"])

    with st.form(f"learn_tool_{selected}"):
        raw_arguments = st.text_area(
            "Tool arguments (JSON)",
            value=json.dumps(EXAMPLES.get(selected, {}), indent=2),
            height=150,
            help="Edit the example using the discovered schema above.",
        )
        submitted = st.form_submit_button("Call remote tool")

    if submitted:
        st.session_state.pop("learn_result", None)
        try:
            arguments = json.loads(raw_arguments)
        except json.JSONDecodeError as error:
            st.error(f"Invalid JSON: {error.msg} (line {error.lineno}, column {error.colno}).")
        else:
            if not isinstance(arguments, dict):
                st.error("Tool arguments must be a JSON object, for example {\"query\": \"Azure Functions\"}.")
            else:
                try:
                    with st.spinner(f"Calling {selected} on Microsoft Learn..."):
                        response = run_exchange(selected, arguments)
                except Exception as error:
                    st.error("Remote tool call failed. Expand the traceback below for the underlying error.")
                    st.exception(error)
                else:
                    st.session_state["learn_result"] = {
                        "request": {
                            "method": "tools/call",
                            "params": {"name": selected, "arguments": arguments},
                        },
                        "response": response,
                    }

    last = st.session_state.get("learn_result")
    if last:
        st.subheader(f"Latest result: {last['request']['params']['name']}")
        st.caption("Content returned by the remote service, not an AI-generated answer.")
        for block in last["response"]["content"]:
            if block["type"] == "text":
                st.markdown(block["text"])
            else:
                st.json(block)
        with st.expander("Inspect MCP request and response"):
            st.caption("Request payload (the SDK supplies the JSON-RPC envelope and request ID)")
            st.json(last["request"])
            st.caption("MCP CallToolResult")
            st.json(last["response"])


if __name__ == "__main__":
    main()
