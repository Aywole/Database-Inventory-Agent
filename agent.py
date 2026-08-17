import os
import requests
import redis
import time
from typing import TypedDict, Dict, Any, Literal
from langgraph.graph import StateGraph, END
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate

# --- Configuration ---
load_dotenv(override=True)
openai_api_key = os.getenv('OPENAI_API_KEY')
if openai_api_key:
    print(f"OpenAI API Key exists and begins {openai_api_key[:8]}")
else:
    print("OpenAI API Key not set")

API_BASE = "http://127.0.0.1:8000"
WAREHOUSES = ["A", "B", "C"]
redis_client = redis.Redis(host='localhost', port=6379, db=0, decode_responses=True)

llm = ChatOpenAI(model="gpt-4o", temperature=0)

# --- State Definition ---
class SyncState(TypedDict):
    item_id: str
    inventories: Dict[str, Dict[str, Any]]
    histories: Dict[str, Any]
    true_count: int
    needs_sync: bool
    conflict_detected: bool
    reasoning: str

# --- Graph Nodes ---

def observe_state(state: SyncState) -> SyncState:
    """Fetches current inventory from all warehouses."""
    print("\n[Node: Observe] Fetching current warehouse states...")
    inventories = {}
    for w in WAREHOUSES:
        resp = requests.get(f"{API_BASE}/{w}/inventory/{state['item_id']}")
        if resp.status_code == 200:
            inventories[w] = resp.json()
    
    # Reset conflict flag on fresh observation
    return {"inventories": inventories, "conflict_detected": False}

def detect_divergence(state: SyncState) -> SyncState:
    """Checks if all warehouse counts match."""
    counts = {w: data["count"] for w, data in state["inventories"].items()}
    print(f"[Node: Detect] Current counts: {counts}")
    
    unique_counts = set(counts.values())
    needs_sync = len(unique_counts) > 1
    
    if not needs_sync:
        print("[Node: Detect] All warehouses in sync. No action needed.")
        
    return {"needs_sync": needs_sync}

def query_history_and_reason(state: SyncState) -> SyncState:
    """Fetches histories and uses LLM to determine the ground truth count."""
    print("[Node: Reason] Discrepancy found! Analyzing transaction histories...")
    histories = {}
    for w in WAREHOUSES:
        resp = requests.get(f"{API_BASE}/{w}/history/{state['item_id']}?limit=3")
        if resp.status_code == 200:
            histories[w] = resp.json()["history"]

    # Use LLM to analyze the logs and determine the true count
    prompt = ChatPromptTemplate.from_messages([
        ("system", "You are an inventory reconciliation AI. Analyze the transaction histories of these three distributed warehouses. Identify which warehouse missed a transaction. Output ONLY an integer representing the true current stock count. No explanation."),
        ("user", "Current states: {inventories}\nHistories: {histories}")
    ])
    
    chain = prompt | llm
    result = chain.invoke({"inventories": state["inventories"], "histories": histories})
    
    true_count = int(result.content.strip())
    print(f"[Node: Reason] LLM determined true count is: {true_count}")

    # --- ADDING A FIVE SECONDS DELAY ---
    print("[Node: Reason] Simulating network lag... waiting for Chaos Script to strike...")
    time.sleep(5)
    
    return {"true_count": true_count, "histories": histories}

def issue_correction(state: SyncState) -> SyncState:
    """Acquires lock and attempts to sync the warehouses using expected versions."""
    print("[Node: Correct] Attempting to acquire distributed lock...")
    lock_key = f"lock:inventory:{state['item_id']}"
    
    # LAYER 2: Distributed Lock (Acquire for 5 seconds)
    lock_acquired = redis_client.set(lock_key, "agent", nx=True, ex=5)
    
    if not lock_acquired:
        print("[Node: Correct] Lock busy (another sync in progress). Retrying...")
        return {"conflict_detected": True} 
    
    try:
        conflict_occurred = False
        for w, data in state["inventories"].items():
            if data["count"] != state["true_count"]:
                print(f"[Node: Correct] Issuing correction for Warehouse {w} from {data['count']} to {state['true_count']}...")
                
                payload = {
                    "new_count": state["true_count"],
                    "expected_version": data["version"], # LAYER 1: OCC
                    "reason": "Agent sync based on history consensus"
                }
                resp = requests.post(f"{API_BASE}/{w}/correct/{state['item_id']}", json=payload)
                
                if resp.status_code == 409:
                    print(f"[Node: Correct] CONFLICT! Warehouse {w} state changed during processing. Aborting sync.")
                    conflict_occurred = True
                    break
        
        return {"conflict_detected": conflict_occurred}
    
    finally:
        # Release the lock
        redis_client.delete(lock_key)

# --- Conditional Edges ---
def check_if_sync_needed(state: SyncState) -> Literal["query_history_and_reason", "__end__"]:
    return "query_history_and_reason" if state["needs_sync"] else "__end__"

def check_for_conflict(state: SyncState) -> Literal["observe_state", "__end__"]:
    return "observe_state" if state["conflict_detected"] else "__end__"

# --- Build Graph ---
workflow = StateGraph(SyncState)

workflow.add_node("observe_state", observe_state)
workflow.add_node("detect_divergence", detect_divergence)
workflow.add_node("query_history_and_reason", query_history_and_reason)
workflow.add_node("issue_correction", issue_correction)

workflow.set_entry_point("observe_state")
workflow.add_edge("observe_state", "detect_divergence")
workflow.add_conditional_edges("detect_divergence", check_if_sync_needed)
workflow.add_edge("query_history_and_reason", "issue_correction")
workflow.add_conditional_edges("issue_correction", check_for_conflict)

sync_agent = workflow.compile()

# --- Execution ---
if __name__ == "__main__":
    print("Starting Sync Agent...")
    initial_state = {"item_id": "ITEM-123"}
    final_state = sync_agent.invoke(initial_state)
    print("\nSync Complete!")
    agent_graph_data = sync_agent.get_graph().draw_mermaid_png()
    with open("agent_graph.png", "wb") as f:
        f.write(agent_graph_data)
    print("Graph saved as agent_graph.png!")