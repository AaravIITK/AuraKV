import os
import json
import time
import logging

logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')

class AuraPersistence:
    def __init__(self, log_filepath: str = "wal.log"):
        self.log_filepath = log_filepath
        self._file = None
        self._open_log()

    def _open_log(self):
        """Open the write-ahead log file in append mode."""
        try:
            # Open file in append mode with line buffering (buffering=1)
            self._file = open(self.log_filepath, "a", encoding="utf-8", buffering=1)
        except IOError as e:
            logging.error(f"Failed to open WAL file {self.log_filepath}: {e}")
            raise

    def log_write(self, op: str, key: str, value: str = None, ttl_seconds: int = None):
        """Log a write transaction (SET/DEL) to disk before committing to memory."""
        if not self._file:
            return

        # Prepare log entry with current timestamp and expiry information
        expiry_time = None
        if op == "SET" and ttl_seconds is not None:
            expiry_time = time.time() + ttl_seconds

        entry = {
            "op": op,
            "key": key,
            "val": value,
            "exp": expiry_time,
            "ts": time.time()
        }

        try:
            # Write transaction as a single JSON line
            self._file.write(json.dumps(entry) + "\n")
            # Force write buffer flush to operating system cache
            self._file.flush()
            
            # Optional: os.fsync(self._file.fileno()) can be called here for 
            # absolute safety (commits cache to hardware disk), but it reduces speed.
            # In interviews, this is the classic tradeoff between durability and performance!
        except IOError as e:
            logging.error(f"Failed to write transaction to WAL: {e}")

    def recover(self, engine) -> int:
        """Read the WAL log file and reconstruct the in-memory database state."""
        if not os.path.exists(self.log_filepath):
            logging.info("No write-ahead log found. Starting with empty database.")
            return 0

        logging.info(f"WAL log found at {self.log_filepath}. Reconstructing database state...")
        recovered_count = 0
        
        try:
            with open(self.log_filepath, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    
                    try:
                        entry = json.loads(line)
                        op = entry.get("op")
                        key = entry.get("key")
                        val = entry.get("val")
                        exp = entry.get("exp")
                        
                        if op == "SET":
                            if exp is not None:
                                # Re-calculate remaining TTL based on current time
                                remaining_ttl = exp - time.time()
                                if remaining_ttl > 0:
                                    engine.set(key, val, int(remaining_ttl))
                                    recovered_count += 1
                                # If remaining_ttl <= 0, the key has expired while the server was down, so skip loading it.
                            else:
                                engine.set(key, val)
                                recovered_count += 1
                                
                        elif op == "DEL":
                            engine.delete(key)
                            # Deleting a key decreases active count
                            recovered_count = max(0, recovered_count - 1)
                            
                    except (json.JSONDecodeError, KeyError) as e:
                        logging.warning(f"Skipping malformed log entry: {line}. Error: {e}")
                        
            logging.info(f"Database recovery complete. Restored {recovered_count} active keys.")
        except IOError as e:
            logging.error(f"Failed to read WAL file during recovery: {e}")

        return recovered_count

    def close(self):
        """Close the write-ahead log file stream."""
        if self._file:
            self._file.close()
            logging.info("WAL file closed successfully.")
