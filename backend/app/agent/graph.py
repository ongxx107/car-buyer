"""The car-buyer workflow as a LangGraph state machine.

    START -> greet -> wait_for_user -> understand
    understand -> wait_for_user                      (question, clarification, off-topic)
               -> build_filters -> search_inventory  (search)
               -> research_listing -> wait_for_user  (details on a listing)
               -> finish -> END
    search_inventory -> rank_listings -> wait_for_user        (matches)
                     -> relax_filters -> search_inventory     (no matches, can loosen)
                     -> no_results -> wait_for_user           (no matches, nothing left)

`wait_for_user` pauses the run with an interrupt. With a checkpointer, a paused run
survives a restart and is resumed by the buyer's next message.
"""

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.agent.nodes import AgentDeps, Nodes, route_after_search, route_after_understand
from app.agent.state import AgentState

# One buyer message advances the graph by a handful of steps; the search/relax
# loop is bounded by the number of relaxation rules. This is a safety margin.
RECURSION_LIMIT = 60


def build_graph(deps: AgentDeps, checkpointer: BaseCheckpointSaver | None) -> CompiledStateGraph:
    nodes = Nodes(deps)
    graph = StateGraph(AgentState)

    graph.add_node("greet", nodes.greet)
    graph.add_node("wait_for_user", nodes.wait_for_user)
    graph.add_node("understand", nodes.understand)
    graph.add_node("build_filters", nodes.build_filters)
    graph.add_node("search_inventory", nodes.search_inventory)
    graph.add_node("relax_filters", nodes.relax_filters)
    graph.add_node("rank_listings", nodes.rank_listings)
    graph.add_node("no_results", nodes.no_results)
    graph.add_node("research_listing", nodes.research_listing)
    graph.add_node("finish", nodes.finish)

    graph.add_edge(START, "greet")
    graph.add_edge("greet", "wait_for_user")
    graph.add_edge("wait_for_user", "understand")
    graph.add_conditional_edges(
        "understand",
        route_after_understand,
        ["build_filters", "research_listing", "finish", "wait_for_user"],
    )
    graph.add_edge("build_filters", "search_inventory")
    graph.add_conditional_edges(
        "search_inventory",
        route_after_search,
        ["rank_listings", "relax_filters", "no_results"],
    )
    graph.add_edge("relax_filters", "search_inventory")
    graph.add_edge("rank_listings", "wait_for_user")
    graph.add_edge("no_results", "wait_for_user")
    graph.add_edge("research_listing", "wait_for_user")
    graph.add_edge("finish", END)

    return graph.compile(checkpointer=checkpointer)


def thread_config(session_id: str) -> dict:
    return {"configurable": {"thread_id": session_id}, "recursion_limit": RECURSION_LIMIT}
