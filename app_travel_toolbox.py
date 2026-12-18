"""Interactive Streamlit MCP demo; no Azure account or model required.

Run: python -m streamlit run app_travel_toolbox.py
Uses the existing streamlit and mcp dependencies (MCP SDK 1.x or 2.x).
Travel tools run in the independent travel_toolbox_server.py subprocess.
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
import streamlit as st


SERVER = Path(__file__).with_name("travel_toolbox_server.py")


async def exchange(tool_name: str | None = None, arguments: dict | None = None) -> dict:
    """Discover or call tools through a real MCP stdio connection."""
    params = StdioServerParameters(command=sys.executable, args=[str(SERVER)])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            if tool_name is None:
                tools = (await session.list_tools()).tools
                return {"tools": [tool.model_dump(mode="json", by_alias=True) for tool in tools]}
            result = await session.call_tool(tool_name, arguments or {})
            response = result.model_dump(mode="json", by_alias=True)
            if response["isError"]:
                details = "\n".join(
                    block.text for block in result.content if block.type == "text"
                )
                raise RuntimeError(details or f"MCP tool {tool_name} failed.")
            return response


def _exchange_in_thread(tool_name: str | None, arguments: dict | None) -> dict:
    # Streamlit's thread may lack Windows subprocess support in its event loop.
    loop = asyncio.ProactorEventLoop() if sys.platform == "win32" else asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(exchange(tool_name, arguments))
    finally:
        try:
            loop.run_until_complete(loop.shutdown_asyncgens())
        finally:
            asyncio.set_event_loop(None)
            loop.close()


def run_exchange(tool_name: str | None = None, arguments: dict | None = None) -> dict:
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(_exchange_in_thread, tool_name, arguments).result()


def error_details(error: BaseException) -> str:
    if isinstance(error, BaseExceptionGroup):
        return "\n".join(error_details(child) for child in error.exceptions)
    return f"{type(error).__name__}: {error}"


def call_tool(name: str, arguments: dict) -> None:
    st.session_state.pop("last_exchange", None)
    try:
        with st.spinner(f"Calling {name} through MCP..."):
            result = run_exchange(name, arguments)
    except Exception as error:
        st.error(error_details(error))
        st.exception(error)
    else:
        st.session_state["last_exchange"] = {
            "request": {"method": "tools/call", "params": {"name": name, "arguments": arguments}},
            "response": result,
        }


def main() -> None:
    st.set_page_config(page_title="Travel Toolbox - MCP Explorer", page_icon=":airplane:", layout="wide")
    st.title("Travel Toolbox - MCP Explorer")
    st.caption("Three Python tools. One real MCP server. No AI model or Azure credentials.")
    st.info("Sample travel data only. Budgets are illustrative, not live prices or booking quotes.")

    with st.sidebar:
        st.header("How MCP works")
        st.code("Streamlit client\n  | JSON-RPC over stdio\nTravelToolbox server\n  | Python functions\nTravel results", language="text")
        st.caption("Each discovery or tool call starts and closes its own server subprocess.")
        discover = st.button("Discover / refresh tools")
        if discover or "travel_tools" not in st.session_state:
            st.session_state.pop("travel_tools", None)
            try:
                with st.spinner("Discovering MCP tools..."):
                    st.session_state["travel_tools"] = run_exchange()["tools"]
            except Exception as error:
                st.error(error_details(error))
                st.exception(error)
        tools = st.session_state.get("travel_tools", [])
        st.metric("Discovered tools", len(tools))
        for tool in tools:
            with st.expander(tool["name"]):
                st.write(tool.get("description", ""))
                st.json(tool["inputSchema"])

    if not tools:
        st.warning("MCP discovery failed. Check the error in the sidebar, then refresh tools.")
        return

    destinations, budget, packing = st.tabs(["Find destinations", "Estimate budget", "Packing checklist"])
    with destinations:
        with st.form("destination_search"):
            style = st.selectbox("Travel style", ["beach", "culture", "adventure"])
            daily = st.number_input("Maximum daily budget per person (USD)", min_value=1, max_value=10000, value=80)
            if st.form_submit_button("Find destinations"):
                call_tool("find_destinations", {"style": style, "max_daily_usd": daily})
    with budget:
        with st.form("trip_budget"):
            st.caption("Use a destination name from Find destinations, for example Bali or Kyoto.")
            destination = st.text_input("Destination", value="Bali")
            days = st.number_input("Trip days", min_value=1, max_value=365, value=7)
            travelers = st.number_input("Travelers", min_value=1, max_value=20, value=1)
            if st.form_submit_button("Estimate budget"):
                call_tool("estimate_budget", {"destination": destination, "days": days, "travelers": travelers})
    with packing:
        with st.form("packing_checklist"):
            packing_style = st.selectbox("Trip style", ["beach", "culture", "adventure"])
            climate = st.selectbox("Climate", ["warm", "cold", "rainy"])
            packing_days = st.number_input("Days away", min_value=1, max_value=365, value=7)
            if st.form_submit_button("Create packing list"):
                call_tool("create_packing_list", {"style": packing_style, "climate": climate, "days": packing_days})

    if "last_exchange" in st.session_state:
        last = st.session_state["last_exchange"]
        st.subheader(f"Latest result: {last['request']['params']['name']}")
        for block in last["response"]["content"]:
            if block["type"] == "text":
                try:
                    data = json.loads(block["text"])
                except json.JSONDecodeError:
                    st.write(block["text"])
                else:
                    st.json(data)
        with st.expander("Inspect MCP request and response"):
            st.caption("Request payload (the SDK supplies the JSON-RPC envelope and request ID)")
            st.json(last["request"])
            st.caption("MCP CallToolResult")
            st.json(last["response"])


if __name__ == "__main__":
    main()
