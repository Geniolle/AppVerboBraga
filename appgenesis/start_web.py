import os
from ipaddress import IPv4Address
from pathlib import Path

def docker_gateway(routes: str) -> str:
    gateways = set()
    for line in routes.splitlines()[1:]:
        fields = line.split()
        if len(fields) >= 8 and fields[1] == fields[7] == "00000000" and int(fields[3], 16) & 3 == 3:
            address = IPv4Address(bytes.fromhex(fields[2])[::-1])
            if not address.is_unspecified:
                gateways.add(str(address))
    if len(gateways) != 1:
        raise RuntimeError("Expected one Docker gateway for the host reverse proxy")
    return gateways.pop()


def main() -> None:
    from scripts.init_db import main as initialize_database

    if os.getenv("TRUST_DOCKER_HOST_PROXY") == "1" and "FORWARDED_ALLOW_IPS" not in os.environ:
        gateway = docker_gateway(Path("/proc/net/route").read_text(encoding="ascii"))
        # Both published deployments bind to host loopback where the host Nginx runs.
        os.environ["FORWARDED_ALLOW_IPS"] = f"127.0.0.1,::1,{gateway}"
    initialize_database()
    os.execvp("uvicorn", ["uvicorn", "appgenesis.web_app:app", "--host", "0.0.0.0", "--port", "8000"])


if __name__ == "__main__":
    main()
