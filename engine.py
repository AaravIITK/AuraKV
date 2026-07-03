import time
import threading
import logging

logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')

class AuraEngine:
    def __init__(self):
        # The main in-memory data store: {key: value}
        self._store = {}
        # Expiry metadata: {key: expiry_timestamp}
        self._expires = {}
        # Reentrant lock to coordinate concurrent multi-threaded reads/writes
        self._lock = threading.RLock()
        
        # Start active background TTL eviction thread
        self._shutdown_eviction = threading.Event()
        self._eviction_thread = threading.Thread(target=self._active_ttl_eviction_loop, daemon=True)
        self._eviction_thread.start()
        logging.info("AuraEngine initialized with background TTL eviction worker.")

    def set(self, key: str, value: str, ttl_seconds: int = None) -> bool:
        """Store key-value pair in memory, optionally setting a TTL expiration."""
        with self._lock:
            self._store[key] = value
            if ttl_seconds is not None and ttl_seconds > 0:
                self._expires[key] = time.time() + ttl_seconds
                logging.debug(f"SET {key} = {value} (TTL: {ttl_seconds}s)")
            else:
                # Remove any existing expiry if overwrite has no TTL
                self._expires.pop(key, None)
                logging.debug(f"SET {key} = {value}")
            return True

    def get(self, key: str) -> str:
        """Retrieve key value. Performs passive (lazy) TTL eviction check."""
        with self._lock:
            # Passive TTL check: if key is expired, delete it and return None
            if self._is_expired(key):
                self._evict_key(key)
                return None
            return self._store.get(key, None)

    def delete(self, key: str) -> bool:
        """Delete key from store and expiry tracking."""
        with self._lock:
            has_key = key in self._store
            self._store.pop(key, None)
            self._expires.pop(key, None)
            return has_key

    def exists(self, key: str) -> bool:
        """Check if key exists and is not expired."""
        with self._lock:
            if self._is_expired(key):
                self._evict_key(key)
                return False
            return key in self._store

    def keys(self) -> list:
        """Return list of active, non-expired keys."""
        active_keys = []
        with self._lock:
            # Clean expired keys before listing
            now = time.time()
            expired_keys = [k for k, exp in self._expires.items() if now > exp]
            for k in expired_keys:
                self._evict_key(k)
                
            active_keys = list(self._store.keys())
        return active_keys

    def clear(self):
        """Reset the database state completely."""
        with self._lock:
            self._store.clear()
            self._expires.clear()

    def _is_expired(self, key: str) -> bool:
        """Check if key has expired (internal use only, does not lock)."""
        if key in self._expires:
            return time.time() > self._expires[key]
        return False

    def _evict_key(self, key: str):
        """Remove key from storage silently (internal use only, does not lock)."""
        self._store.pop(key, None)
        self._expires.pop(key, None)
        logging.info(f"Evicted expired key: {key}")

    def _active_ttl_eviction_loop(self):
        """Active background eviction loop running on a separate daemon thread."""
        while not self._shutdown_eviction.is_set():
            time.sleep(1.0)  # Check expiration every 1 second
            with self._lock:
                now = time.time()
                expired = [k for k, exp in self._expires.items() if now > exp]
                for key in expired:
                    self._evict_key(key)

    def shutdown(self):
        """Stop background eviction thread cleanly."""
        self._shutdown_eviction.set()
        if self._eviction_thread.is_alive():
            self._eviction_thread.join(timeout=2.0)
        logging.info("AuraEngine background worker shutdown completed.")
