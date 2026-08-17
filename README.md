# Concurrent Inventory Synchroniser Agent

A LangGraph-based AI agent that monitors, reasons about, and synchronises inventory counts across distributed warehouse systems. This project demonstrates how to safely combine Large Language Models (LLMs) with strict distributed systems principles to prevent data corruption during asynchronous, concurrent updates.

## The Problem & Solution

When keeping multiple independent systems in sync, race conditions are a major risk. If an agent reads state, takes 3 seconds to reason about the correct fix, and writes a correction, a live customer order could have altered the state during those 3 seconds. Overwriting that new state causes data loss.

This agent prevents corruption using **Two-Layer Concurrency Control**:
1. **Optimistic Concurrency Control (OCC):** Every inventory item has a version number. The agent must provide the `expected_version` when issuing a correction. If a live order altered the version while the agent was "thinking", the API rejects the update (`409 Conflict`), and the agent loops back to re-evaluate.
2. **Distributed Locking:** The agent acquires a short-lived Redis lock before applying cross-warehouse corrections, preventing multiple sync operations from overlapping.

## Technology Stack
* **Agent Framework:** [LangGraph](https://python.langchain.com/docs/langgraph) (Python)
* **LLM:** OpenAI (`gpt-4o`)
* **Stubs & APIs:** FastAPI + SQLite (Write-Ahead Logging enabled)
* **Concurrency Tools:** Redis (Distributed Locks)

---

## Getting Started

### Prerequisites
1. **Python 3.9+**
2. **Redis Server** running locally (Default port 6379). 
3. **OpenAI API Key**

### Installation

1. Clone the repository:
2. Install the dependencies
3. Set your OpenAI API key in the root of the workspace in a .env file.

### Steps
1. Create a virtual environment & activate it
   ```
       python -m venv .venv
       source .venv/bin/activate 
    ```
1. Run the web server
   ``` uvicorn warehouses:app --port 8000  ```
2. Run the Redis server
   ``` sudo service redis-server start  ```
3. Run the chaos script
   ``` python chaos.py  ```
4. Run the agent script
   ``` python agent.py   ```