#!/usr/bin/env python3
import argparse, json, socket, sys, binascii

# python-can for easy SocketCAN injection
try:
    import can
except ImportError:
    sys.stderr.write("python-can missing. Install: pip3 install python-can\n")
    sys.exit(1)

# Goal of this program:
# Connect a udp port to a virtual can port.


def parse_csv(line: str):
    """
    Expected CSV shape (matches many ESP32 examples):
      type,format,id,length,d0,d1,d2,d3,d4,d5,d6,d7
    e.g. "Data frame","Extended",0x18f00400,8,0x00,0x00,0x00,0x00,0x40,0x00,
    """
    # split, trim, and strip quotes on every token
    parts = [p.strip().strip('"') for p in line.strip().split(",")]
    if len(parts) < 4:
        raise ValueError("CSV needs at least: type,format,id,length")

    _, fmt, rid_s, dlc_s, *data_hex = parts

    # ID: allow hex (0x...) or decimal
    rid = int(rid_s, 16) if rid_s.lower().startswith("0x") else int(rid_s)

    dlc = int(dlc_s)
    if not (0 <= dlc <= 8):
        raise ValueError("DLC out of range")

    # Clean data bytes: drop empty ones (handles trailing comma), strip 0x
    cleaned = []
    for b in data_hex:
        b = b.strip()
        if not b:
            continue
        if b.lower().startswith("0x"):
            b = b[2:]
        if len(b) == 1:
            b = "0" + b  # normalize single nibble like '4' -> '04'
        cleaned.append(b)

    # Pad with zeros if fewer than DLC, clamp to DLC and 8
    if len(cleaned) < dlc:
        cleaned += ["00"] * (dlc - len(cleaned))
    cleaned = cleaned[:min(dlc, 8)]

    data = bytes(int(x, 16) for x in cleaned)

    # Extended frame if format says so or ID > 11-bit
    is_ext = fmt.lower().startswith("ext") or (rid > 0x7FF)
    return rid, data, is_ext, False


def parse_line(s: str):
    s = s.strip()
    if not s:
        raise ValueError("empty")
    return parse_csv(s)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--iface", default="vcan0", help="SocketCAN interface to inject into")
    ap.add_argument("--bind", default="0.0.0.0", help="UDP bind address")
    ap.add_argument("--port", type=int, default=22222, help="UDP port to listen on")
    ap.add_argument("--mtu", type=int, default=2048, help="max UDP payload to read")
    args = ap.parse_args()

    bus = can.interface.Bus(bustype="socketcan", channel=args.iface)

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((args.bind, args.port))
    print(f"Listening UDP {args.bind}:{args.port} → {args.iface}")

    while True:
        payload, addr = sock.recvfrom(args.mtu)
        # support newline-batched payloads
        for raw in payload.splitlines():
            if not raw.strip():
                continue
            try:
                rid, data, is_ext, is_rtr = parse_line(raw.decode("utf-8"))
                msg = can.Message(
                    arbitration_id=rid,
                    is_extended_id=is_ext,
                    is_remote_frame=is_rtr,
                    data=data
                )
                bus.send(msg, timeout=0.02)
            except Exception as e:
                sys.stderr.write(f"[{addr}] drop: {e} | {raw!r}\n")

if __name__ == "__main__":
    main()
