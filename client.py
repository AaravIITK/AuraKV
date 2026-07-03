import socket
import sys

class AuraClient:
    def __init__(self, host: str = "127.0.0.1", port: int = 8088):
        self.host = host
        self.port = port
        self.socket = None

    def connect(self) -> bool:
        """Establish TCP connection with the AuraKV server."""
        try:
            self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.socket.connect((self.host, self.port))
            return True
        except ConnectionRefusedError:
            print(f"Connection error: Could not connect to AuraKV server at {self.host}:{self.port}.")
            print("Make sure server.py is running and listening on this port.")
            return False
        except Exception as e:
            print(f"Network error occurred during connection: {e}")
            return False

    def send_command(self, cmd: str) -> str:
        """Send command to the database server and await responses."""
        if not self.socket:
            return "ERR Not connected"
        try:
            # Append newline to signify end-of-command for server
            self.socket.sendall((cmd + "\n").encode("utf-8"))
            
            # Read response (terminated by newline)
            response = self.socket.recv(4096).decode("utf-8")
            return response.strip()
        except (socket.error, ConnectionResetError) as e:
            return f"ERR Connection lost: {e}"

    def run_repl(self):
        """Starts the interactive read-eval-print-loop (REPL) shell."""
        print("==================================================")
        print(" AuraKV CLI Shell v1.0")
        print(" Connects to AuraKV Database Server over TCP")
        print(" Commands: SET <key> <val> [EX seconds], GET <key>, DEL <key>, KEYS, PING")
        print(" Type 'exit' or 'quit' to close.")
        print("==================================================")
        
        try:
            while True:
                try:
                    cmd = input("aurakv> ").strip()
                except EOFError:
                    print("\nGoodbye!")
                    break
                    
                if not cmd:
                    continue
                
                if cmd.lower() in ("exit", "quit"):
                    print("Disconnecting. Goodbye!")
                    break
                
                response = self.send_command(cmd)
                self._print_formatted_response(response)
        except KeyboardInterrupt:
            print("\nSession interrupted. Goodbye!")
        finally:
            self.close()

    def _print_formatted_response(self, response: str):
        """Printers helpers for colored/organized feedback in the terminal."""
        if response.startswith("ERR "):
            print(f"\033[91m(error) {response[4:]}\033[0m")  # Red
        elif response == "NIL":
            print("\033[90m(nil)\033[0m")                  # Grey
        elif response == "OK" or response == "DELETED" or response == "PONG":
            print(f"\033[92m{response}\033[0m")               # Green
        elif response.startswith("VALUE "):
            print(f'"{response[6:]}"')
        else:
            print(response)

    def close(self):
        """Close connection socket cleanly."""
        if self.socket:
            self.socket.close()

if __name__ == "__main__":
    client = AuraClient(port=8088)
    
    # Check if commands are passed via shell CLI arguments directly
    if len(sys.argv) > 1:
        cmd_string = " ".join(sys.argv[1:])
        if client.connect():
            res = client.send_command(cmd_string)
            print(res)
            client.close()
    else:
        # Launch interactive REPL mode
        if client.connect():
            client.run_repl()
