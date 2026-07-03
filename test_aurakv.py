import unittest
import time
import os
import threading
from engine import AuraEngine
from persistence import AuraPersistence

class TestAuraEngine(unittest.TestCase):
    def setUp(self):
        self.engine = AuraEngine()

    def tearDown(self):
        self.engine.shutdown()

    def test_basic_crud(self):
        """Test standard GET, SET, DEL, and EXISTS operations."""
        self.assertTrue(self.engine.set("name", "Aarav"))
        self.assertEqual(self.engine.get("name"), "Aarav")
        self.assertTrue(self.engine.exists("name"))
        
        self.assertTrue(self.engine.delete("name"))
        self.assertFalse(self.engine.exists("name"))
        self.assertIsNone(self.engine.get("name"))

    def test_ttl_eviction(self):
        """Test TTL expiration and passive/active cleanup."""
        # Set a key with 1 second TTL
        self.engine.set("temp", "expiring_val", ttl_seconds=1)
        self.assertTrue(self.engine.exists("temp"))
        
        # Wait 1.5 seconds for TTL to elapse
        time.sleep(1.5)
        
        # Verify it has expired and returned None (evicted passively/actively)
        self.assertIsNone(self.engine.get("temp"))
        self.assertFalse(self.engine.exists("temp"))

    def test_keys_listing(self):
        """Test correct retrieval of active, unexpired keys."""
        self.engine.set("k1", "v1")
        self.engine.set("k2", "v2")
        self.engine.set("temp", "exp", ttl_seconds=1)
        
        active_keys = self.engine.keys()
        self.assertIn("k1", active_keys)
        self.assertIn("k2", active_keys)
        self.assertIn("temp", active_keys)
        
        time.sleep(1.2)
        active_keys_after_expiry = self.engine.keys()
        self.assertIn("k1", active_keys_after_expiry)
        self.assertNotIn("temp", active_keys_after_expiry)


class TestAuraPersistence(unittest.TestCase):
    def setUp(self):
        self.test_log = "test_wal.log"
        if os.path.exists(self.test_log):
            os.remove(self.test_log)
        self.persistence = AuraPersistence(self.test_log)
        self.engine = AuraEngine()

    def tearDown(self):
        self.persistence.close()
        self.engine.shutdown()
        if os.path.exists(self.test_log):
            os.remove(self.test_log)

    def test_wal_durability_and_recovery(self):
        """Write keys to WAL, simulate crash/restart, and verify recovery."""
        # Log operations
        self.persistence.log_write("SET", "c1", "val1")
        self.persistence.log_write("SET", "c2", "val2")
        self.persistence.log_write("SET", "temp", "temp_val", ttl_seconds=10)
        self.persistence.log_write("DEL", "c1")
        
        # Close persistence stream to flush
        self.persistence.close()
        
        # Check that WAL file exists and contains transactions
        self.assertTrue(os.path.exists(self.test_log))
        
        # Recover log into a clean engine
        recovery_engine = AuraEngine()
        new_persistence = AuraPersistence(self.test_log)
        
        new_persistence.recover(recovery_engine)
        
        # Assert database state matches logged transaction sequence
        self.assertIsNone(recovery_engine.get("c1")) # Was deleted
        self.assertEqual(recovery_engine.get("c2"), "val2") # Still active
        self.assertEqual(recovery_engine.get("temp"), "temp_val") # Unexpired TTL active
        
        new_persistence.close()
        recovery_engine.shutdown()


class TestAuraConcurrency(unittest.TestCase):
    def setUp(self):
        self.engine = AuraEngine()

    def tearDown(self):
        self.engine.shutdown()

    def test_concurrent_writes(self):
        """Stress test database thread safety with concurrent worker threads writing to keys."""
        threads = []
        num_threads = 20
        iterations = 100
        
        def worker(thread_idx):
            for i in range(iterations):
                key = f"key_{thread_idx}_{i}"
                self.engine.set(key, f"val_{i}")
                
        # Spawn threads
        for t in range(num_threads):
            thread = threading.Thread(target=worker, args=(t,))
            threads.append(thread)
            thread.start()
            
        # Join all threads
        for thread in threads:
            thread.join()
            
        # Total keys expected: num_threads * iterations
        active_keys = self.engine.keys()
        self.assertEqual(len(active_keys), num_threads * iterations)
        
        # Confirm integrity of values
        self.assertEqual(self.engine.get("key_0_0"), "val_0")
        self.assertEqual(self.engine.get(f"key_{num_threads-1}_{iterations-1}"), f"val_{iterations-1}")


if __name__ == "__main__":
    unittest.main()
