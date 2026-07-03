import socket
import threading
import logging
import sys
from engine import AuraEngine
from persistence import AuraPersistence

logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] (%(threadName)s) %(message)s')

class AuraServer:
    def __init__(self, host: str = "127.0.0.1", port: int = 8088):
        self.host = host
        self.port = port
        
        # Initialize database engine and persistence logging
        self.engine = AuraEngine()
        self.persistence = AuraPersistence("wal.log")
        
        # Recover database state from log
        self.persistence.recover(self.engine)
        
        self.server_socket = None
        self._is_running = False
        self._threads = []
        self._lock = threading.Lock()

    def start(self):
        """Bind TCP socket and start listening for connections."""
        self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        
        try:
            self.server_socket.bind((self.host, self.port))
            self.server_socket.listen(5)
            self._is_running = True
            logging.info(f"AuraServer listening on TCP://{self.host}:{self.port}")
        except Exception as e:
            logging.error(f"Failed to bind server to {self.host}:{self.port} - {e}")
            sys.exit(1)

        # Accept loop runs in main thread or separate thread
        try:
            while self._is_running:
                # Set timeout so server accept doesn't block forever on shutdown
                self.server_socket.settimeout(1.0)
                try:
                    client_socket, client_address = self.server_socket.accept()
                    logging.info(f"Accepted connection from client {client_address}")
                    
                    # Spawn a thread to handle client commands concurrently
                    client_thread = threading.Thread(
                        target=self._handle_client, 
                        args=(client_socket, client_address),
                        name=f"ClientHandler-{client_address[1]}"
                    )
                    client_thread.daemon = True
                    client_thread.start()
                    
                    with self._lock:
                        self._threads.append(client_thread)
                except socket.timeout:
                    continue
                except Exception as e:
                    if self._is_running:
                        logging.error(f"Error accepting connection: {e}")
                    break
        except KeyboardInterrupt:
            logging.info("KeyboardInterrupt received. Shutting down server...")
        finally:
            self.stop()

    def _handle_client(self, client_socket, client_address):
        """Processes client request loop inside a dedicated thread."""
        buffer = ""
        try:
            while self._is_running:
                data = client_socket.recv(1024)
                if not data:
                    # Client closed connection
                    logging.info(f"Client {client_address} disconnected.")
                    break
                
                buffer += data.decode("utf-8")
                while "\n" in buffer:
                    line, buffer = buffer.split("\n", 1)
                    line = line.strip()
                    if not line:
                        continue
                    
                    response = self._process_command(line)
                    client_socket.sendall((response + "\n").encode("utf-8"))
        except ConnectionResetError:
            logging.warning(f"Client {client_address} reset connection abruptly.")
        except Exception as e:
            logging.error(f"Error handling client {client_address}: {e}")
        finally:
            client_socket.close()

    def _process_command(self, cmd_line: str) -> str:
        """Parse and execute commands, coordinating writing to WAL and Memory."""
        tokens = cmd_line.split()
        if not tokens:
            return "ERR Empty command"
        
        op = tokens[0].upper()
        
        # PING command
        if op == "PING":
            return "PONG"
            
        # GET command: GET key
        elif op == "GET":
            if len(tokens) < 2:
                return "ERR Syntax: GET <key>"
            key = tokens[1]
            val = self.engine.get(key)
            return f"VALUE {val}" if val is not None else "NIL"
            
        # SET command: SET key value [EX seconds]
        elif op == "SET":
            if len(tokens) < 3:
                return "ERR Syntax: SET <key> <value> [EX <seconds>]"
            key = tokens[1]
            val = tokens[2]
            
            # Parse optional TTL expiration
            ttl = None
            if len(tokens) > 3:
                if len(tokens) < 5 or tokens[3].upper() != "EX":
                    return "ERR Syntax: SET <key> <value> [EX <seconds>]"
                try:
                    ttl = int(tokens[4])
                    if ttl <= 0:
                        return "ERR TTL must be a positive integer"
                except ValueError:
                    return "ERR Expiry time must be an integer"
            
            # Mutative operation: Write-Ahead Logging (WAL) first to ensure durability!
            self.persistence.log_write("SET", key, val, ttl)
            
            # Commit to In-Memory state
            self.engine.set(key, val, ttl)
            return "OK"
            
        # DEL command: DEL key
        elif op == "DEL":
            if len(tokens) < 2:
                return "ERR Syntax: DEL <key>"
            key = tokens[1]
            
            # Log mutation to WAL first
            self.persistence.log_write("DEL", key)
            
            # Commit to memory
            deleted = self.engine.delete(key)
            return "DELETED" if deleted else "NOT_FOUND"
            
        # EXISTS command: EXISTS key
        elif op == "EXISTS":
            if len(tokens) < 2:
                return "ERR Syntax: EXISTS <key>"
            key = tokens[1]
            return "1" if self.engine.exists(key) else "0"
            
        # KEYS command: list all keys
        elif op == "KEYS":
            active_keys = self.engine.keys()
            return " ".join(active_keys) if active_keys else "NIL"
            
        else:
            return f"ERR Unknown command: {op}"

    def stop(self):
        """Gracefully release network sockets, stop background workers, and close file descriptors."""
        logging.info("Shutting down AuraServer...")
        self._is_running = False
        
        # Close main server socket
        if self.server_socket:
            try:
                self.server_socket.close()
            except Exception as e:
                logging.error(f"Error closing server socket: {e}")
                
        # Shutdown engine workers
        self.engine.shutdown()
        
        # Close persistence stream
        self.persistence.close()
        logging.info("AuraServer shutdown complete.")

if __name__ == "__main__":
    server = AuraServer(port=8088)
    server.start()
