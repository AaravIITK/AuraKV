# ⚡ AuraKV: Concurrent In-Memory Key-Value Database

A high-performance, thread-safe, in-memory key-value database built from scratch in Python. AuraKV features TCP socket-based client-server networking, concurrent multi-threading, active/passive Time-To-Live (TTL) key eviction, and Write-Ahead Logging (WAL) for durability and crash recovery.

---

## 🏗️ System Architecture

AuraKV is structured into four main layers:

```
                  +--------------------------------+
                  |    Interactive CLI Client      |
                  +---------------+----------------+
                                  | (TCP Socket)
                                  v
                  +---------------+----------------+
                  |  Multi-threaded TCP Server     |
                  +---------------+----------------+
                                  |
            +---------------------+---------------------+
            | (Log first)                               | (Commit next)
            v                                           v
+-----------+------------+                  +-----------+------------+
|   Durability Engine    |                  |  In-Memory Storage Core|
| (Write-Ahead Log AOF)  |                  | (Thread-Safe Dict lock)|
+------------------------+                  +-----------+------------+
                                                        |
                                                        v
                                            +-----------+------------+
                                            |   TTL Eviction Engine  |
                                            | (Background thread loop|
                                            +------------------------+
```

1. **Client Interface (`client.py`)**: A command-line REPL shell that connects to the server over TCP. It sends text commands and parses responses.
2. **Network Server (`server.py`)**: A TCP server that listens on port `8088`. For every connecting client, it spawns a separate worker thread to handle commands concurrently.
3. **Database Engine (`engine.py`)**: A thread-safe data store wrapped in a Reentrant Lock (`threading.RLock()`). It handles all database operations and executes eviction logic.
4. **Durability Engine (`persistence.py`)**: Implements Write-Ahead Logging (WAL). All write/delete mutations are appended to `wal.log` and flushed to disk *before* committing to memory. On startup, the server parses the log to reconstruct memory state.

---

## ✨ Features

- **Standard Key-Value Commands**: `SET key val`, `GET key`, `DEL key`, `EXISTS key`, `KEYS`, and `PING`.
- **Automatic TTL Expiration**: `SET key val EX 10` automatically deletes the key after 10 seconds.
- **Eviction Strategy**: Combines **active background sweeps** (background daemon thread runs every 1 second) and **passive checks** (lazy check during `GET` requests).
- **Write-Ahead Logging**: Log-based durability ensures zero data loss upon server restart or system crash.
- **Multithreaded Thread-Safety**: Coordinated locking protects data integrity against concurrent writer race conditions.

---

## 🚀 Running the Database

### 1. Run the Server
Launch the TCP database server:
```bash
python server.py
```

### 2. Run the Interactive Client
Open a separate terminal and start the interactive database shell:
```bash
python client.py
```
Inside the prompt, try running some database commands:
```text
aurakv> PING
PONG
aurakv> SET name Aarav
OK
aurakv> GET name
"Aarav"
aurakv> SET temp_token abc EX 5
OK
aurakv> GET temp_token
"abc"
aurakv> (wait 5 seconds)
aurakv> GET temp_token
(nil)
```

### 3. Run Integration & Concurrency Tests
Run the unit, integration, and concurrent stress tests:
```bash
python test_aurakv.py
```

---

## 💼 Interview Guide: Key Technical Trade-offs

Be prepared to answer these systems design questions during interviews:

### Q1: Why did you choose a multithreaded server model over Redis’s single-threaded event loop?
* **Answer**: Redis uses a single-threaded event loop (via `epoll`/`select` I/O multiplexing) to avoid the overhead of context switching and thread locks. For AuraKV, I chose a **multithreaded server model** specifically to demonstrate **concurrency control and mutual exclusion**. It allowed me to design thread-safe data structures using Python's `threading.RLock`, showing how to coordinate concurrent writes and reads without encountering race conditions.

### Q2: What is the Write-Ahead Logging (WAL) tradeoff between durability and performance?
* **Answer**: In AuraKV, every write is logged to `wal.log` and we call `file.flush()` to ensure the operating system writes it. For absolute durability, we can call `os.fsync(fd)`, which forces the physical drive to write the data, but blocks the thread until disk I/O finishes (high latency). For higher performance, we can flush asynchronously (e.g., every 1 second), introducing a tiny window of potential data loss in exchange for massive write throughput.

### Q3: How does key eviction work, and why not use active sweeps only?
* **Answer**: AuraKV uses a hybrid eviction model:
  1. **Active Eviction**: A background worker thread sweeps keys periodically. If we rely *only* on this, sweeping thousands of keys every second consumes significant CPU power.
  2. **Passive (Lazy) Eviction**: When a user reads a key, we check its expiration. If expired, we delete it immediately.
  By combining both, we ensure expired keys are cleaned up quickly when accessed, while the background thread can run less frequently (e.g. once per second) to clean up stale, unaccessed keys without wasting CPU resources.
