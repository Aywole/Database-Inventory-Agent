import asyncio
import httpx
import time

API_BASE = "http://127.0.0.1:8000"
ITEM_ID = "ITEM-123"

async def send_order(client, warehouse, quantity):
    """Simulates a live customer order."""
    print(f"[Live Traffic] Sending order for {quantity} to Warehouse {warehouse}...")
    resp = await client.post(
        f"{API_BASE}/{warehouse}/order/{ITEM_ID}",
        json={"quantity": quantity}
    )
    data = resp.json()
    print(f"[Live Traffic] Warehouse {warehouse} updated to {data.get('new_count')} (Version {data.get('new_version')})")

async def main():
    async with httpx.AsyncClient() as client:
        print("--- STARTING CHAOS TEST ---")
        
        # STEP 1: The Network Partition (Intentional Discrepancy)
        print("\n1. Simulating network failure. Order arrives at A and C, but drops at B...")
        await asyncio.gather(
            send_order(client, "A", 5),
            send_order(client, "C", 5)
        )
        
        print("\n>>> DIVERGENCE CREATED. START YOUR LANGGRAPH AGENT NOW! <<<")
        print("Waiting 10 seconds for the Agent to observe the state and query the LLM...")
        
        await asyncio.sleep(10) # Wait for the agent to enter the LLM reasoning phase
        
        # STEP 2: The Race Condition
        print("\n2. INJECTING RACE CONDITION! Sending late order to Warehouse B...")
        # The agent expects B to be at Version X, but this order will bump it to Version X+1
        await send_order(client, "B", 2)
        
        print("\n--- CHAOS TEST COMPLETE ---")
        print("Watch the Agent terminal to see it handle the 409 Conflict and re-sync!")

if __name__ == "__main__":
    asyncio.run(main())