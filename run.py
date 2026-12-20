"""Start the application:   python run.py          (this computer only)
                            python run.py --lan    (also phones on the same Wi-Fi)"""
import os
import socket
import sys
from pathlib import Path

import uvicorn

BACKEND = Path(__file__).resolve().parent / "backend"
sys.path.insert(0, str(BACKEND))


def lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
    except OSError:
        return "<this computer's IP address>"


if __name__ == "__main__":
    lan = "--lan" in sys.argv
    print("\n  Open on this computer:  http://127.0.0.1:8000")
    if lan:
        print(f"  Open on a phone:        http://{lan_ip()}:8000")
        if "<" not in lan_ip():
            os.environ.setdefault("CKD_FIELD_URL", f"http://{lan_ip()}:8000")  # shown on field workers' sign-in details
        print("  Use --lan only on a trusted network: the connection is not encrypted.")
        print("  GPS: phones share their location only with https:// addresses, so \"Record location\" does not work on")
        print("  this http:// address. Interviews still work; for GPS use the online (https) address.")
    print()
    uvicorn.run("app.main:app", host="0.0.0.0" if lan else "127.0.0.1", port=8000, app_dir=str(BACKEND))
