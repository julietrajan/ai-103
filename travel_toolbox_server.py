"""Travel demo MCP server with sample data, not live travel information.

Run standalone: python travel_toolbox_server.py
Supports MCP Python SDK 1.x and 2.x.
"""

from importlib.metadata import version
from typing import Annotated, Literal

from pydantic import Field

if int(version("mcp").split(".")[0]) >= 2:
    from mcp.server.mcpserver import MCPServer
else:
    from mcp.server.fastmcp import FastMCP as MCPServer


mcp = MCPServer("TravelToolbox")

DESTINATIONS = [
    {"name": "Bali", "country": "Indonesia", "style": "beach", "daily_usd": 60},
    {"name": "Phuket", "country": "Thailand", "style": "beach", "daily_usd": 45},
    {"name": "Kyoto", "country": "Japan", "style": "culture", "daily_usd": 100},
    {"name": "Rome", "country": "Italy", "style": "culture", "daily_usd": 120},
    {"name": "Pokhara", "country": "Nepal", "style": "adventure", "daily_usd": 50},
    {"name": "Queenstown", "country": "New Zealand", "style": "adventure", "daily_usd": 120},
]


@mcp.tool()
def find_destinations(
    style: Literal["beach", "culture", "adventure"],
    max_daily_usd: Annotated[int, Field(ge=1, le=10000)],
) -> dict:
    """Find sample destinations within a per-person daily budget in USD."""
    matches = [
        destination.copy()
        for destination in DESTINATIONS
        if destination["style"] == style
        and destination["daily_usd"] <= max_daily_usd
    ]
    return {"destinations": matches, "count": len(matches), "data_source": "demo"}


@mcp.tool()
def estimate_budget(
    destination: str,
    days: Annotated[int, Field(ge=1, le=365)],
    travelers: Annotated[int, Field(ge=1, le=20)] = 1,
) -> dict:
    """Estimate a sample trip budget. Flights, visas, and insurance are excluded."""
    match = next(
        (item for item in DESTINATIONS if item["name"].casefold() == destination.strip().casefold()),
        None,
    )
    if match is None:
        raise ValueError("Unknown destination. Use a name returned by find_destinations.")

    total = match["daily_usd"] * days * travelers
    accommodation = total * 40 // 100
    food = total * 30 // 100
    return {
        "destination": match["name"],
        "days": days,
        "travelers": travelers,
        "currency": "USD",
        "breakdown": {
            "accommodation": accommodation,
            "food": food,
            "transport_and_activities": total - accommodation - food,
        },
        "total": total,
        "excluded": ["flights", "visas", "insurance"],
        "data_source": "demo",
    }


@mcp.tool()
def create_packing_list(
    style: Literal["beach", "culture", "adventure"],
    climate: Literal["warm", "cold", "rainy"],
    days: Annotated[int, Field(ge=1, le=365)],
) -> dict:
    """Build a packing checklist by travel style, climate, and trip length."""
    style_items = {
        "beach": ["Swimwear", "Beach towel", "Sandals"],
        "culture": ["Comfortable walking shoes", "Modest clothing", "Day bag"],
        "adventure": ["Hiking shoes", "Daypack", "First-aid kit"],
    }
    climate_items = {
        "warm": ["Sunscreen", "Sun hat", "Lightweight clothing"],
        "cold": ["Warm layers", "Gloves", "Insulated jacket"],
        "rainy": ["Rain jacket", "Waterproof bag", "Spare socks"],
    }
    return {
        "essentials": ["Travel documents", "Phone charger", "Reusable water bottle"],
        "style_items": style_items[style],
        "climate_items": climate_items[climate],
        "clothing_sets": min(days, 7),
        "laundry_note": "Plan laundry every 7 days." if days > 7 else "No planned laundry needed.",
    }


if __name__ == "__main__":
    mcp.run(transport="stdio")
