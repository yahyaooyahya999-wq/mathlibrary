import socket


def get_lan_ipv4_addresses():
    """Return non-loopback IPv4 addresses of this machine (LAN)."""
    ips = set()
    # Addresses registered for the machine hostname
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127.") and not ip.startswith("169.254."):
                ips.add(ip)
    except Exception:
        pass
    # Route-based detection (works even if hostname lookup fails)
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127.") and not ip.startswith("169.254."):
                ips.add(ip)
        finally:
            s.close()
    except Exception:
        pass
    return sorted(ips)


def get_hostname():
    try:
        return socket.gethostname()
    except Exception:
        return ""


def lan_urls(port):
    return [f"http://{ip}:{port}" for ip in get_lan_ipv4_addresses()]
