import sqlite3
import datetime
from fastapi import FastAPI, HTTPException, Path
from pydantic import BaseModel

app = FastAPI(title="Distributed Warehouse Stubs")

WAREHOUSES = ["A", "B", "C"]

# --- Pydantic Models ---
class OrderRequest(BaseModel):
    quantity: int

class CorrectionRequest(BaseModel):
    new_count: int
    expected_version: int
    reason: str

# --- Database Setup ---
def get_db(warehouse_id: str):
    """Connects to a warehouse-specific SQLite DB and enables WAL mode."""
    conn = sqlite3.connect(f"warehouse_{warehouse_id}.db", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn

def init_dbs():
    """Initializes tables and dummy data for all warehouses."""
    for w_id in WAREHOUSES:
        with get_db(w_id) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS inventory (
                    item_id TEXT PRIMARY KEY,
                    count INTEGER,
                    version INTEGER
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    item_id TEXT,
                    action TEXT,
                    quantity_change INTEGER,
                    final_count INTEGER,
                    timestamp TEXT
                )
            """)
            # Seed dummy data if empty
            cursor = conn.execute("SELECT count FROM inventory WHERE item_id = 'ITEM-123'")
            if not cursor.fetchone():
                conn.execute(
                    "INSERT INTO inventory (item_id, count, version) VALUES ('ITEM-123', 100, 1)"
                )
                conn.execute(
                    """INSERT INTO history (item_id, action, quantity_change, final_count, timestamp) 
                       VALUES ('ITEM-123', 'INITIAL_STOCK', 100, 100, ?)""",
                    (datetime.datetime.now(datetime.timezone.utc).isoformat(),)
                )

init_dbs()

# --- API Endpoints ---

@app.get("/{warehouse_id}/inventory/{item_id}")
def get_inventory(warehouse_id: str, item_id: str):
    if warehouse_id not in WAREHOUSES:
        raise HTTPException(status_code=404, detail="Warehouse not found")
    
    with get_db(warehouse_id) as conn:
        row = conn.execute("SELECT count, version FROM inventory WHERE item_id = ?", (item_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Item not found")
        return {"warehouse": warehouse_id, "item_id": item_id, "count": row["count"], "version": row["version"]}

@app.get("/{warehouse_id}/history/{item_id}")
def get_history(warehouse_id: str, item_id: str, limit: int = 5):
    with get_db(warehouse_id) as conn:
        rows = conn.execute(
            "SELECT action, quantity_change, final_count, timestamp FROM history WHERE item_id = ? ORDER BY id DESC LIMIT ?", 
            (item_id, limit)
        ).fetchall()
        return {"warehouse": warehouse_id, "history": [dict(r) for r in rows]}

@app.post("/{warehouse_id}/order/{item_id}")
def simulate_live_order(warehouse_id: str, item_id: str, order: OrderRequest):
    """Simulates a normal customer order hitting the warehouse."""
    with get_db(warehouse_id) as conn:
        row = conn.execute("SELECT count, version FROM inventory WHERE item_id = ?", (item_id,)).fetchone()
        
        new_count = row["count"] - order.quantity
        new_version = row["version"] + 1
        
        conn.execute("UPDATE inventory SET count = ?, version = ? WHERE item_id = ?", (new_count, new_version, item_id))
        conn.execute(
            "INSERT INTO history (item_id, action, quantity_change, final_count, timestamp) VALUES (?, ?, ?, ?, ?)",
            (item_id, f"ORDER_{order.quantity}", -order.quantity, new_count, datetime.datetime.now(datetime.timezone.utc).isoformat())
        )
        conn.commit()
        return {"status": "success", "new_count": new_count, "new_version": new_version}

@app.post("/{warehouse_id}/correct/{item_id}")
def correct_inventory(warehouse_id: str, item_id: str, req: CorrectionRequest):
    """The Agent's tool to fix discrepancies. Protected by Optimistic Concurrency Control."""
    with get_db(warehouse_id) as conn:
        row = conn.execute("SELECT count, version FROM inventory WHERE item_id = ?", (item_id,)).fetchone()
        
        # LAYER 1 CONCURRENCY CONTROL: The version check
        if row["version"] != req.expected_version:
            raise HTTPException(
                status_code=409, 
                detail=f"Conflict: Expected version {req.expected_version}, but warehouse is at version {row['version']}."
            )
            
        new_version = row["version"] + 1
        change = req.new_count - row["count"]
        
        conn.execute("UPDATE inventory SET count = ?, version = ? WHERE item_id = ?", (req.new_count, new_version, item_id))
        conn.execute(
            "INSERT INTO history (item_id, action, quantity_change, final_count, timestamp) VALUES (?, ?, ?, ?, ?)",
            (item_id, f"AGENT_CORRECTION: {req.reason}", change, req.new_count, datetime.datetime.now(datetime.timezone.utc).isoformat())
        )
        conn.commit()
        return {"status": "corrected", "new_count": req.new_count, "new_version": new_version}