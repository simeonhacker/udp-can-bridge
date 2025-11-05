#!/usr/bin/env python3
import argparse, json, socket, sys, binascii

# python-can for easy SocketCAN injection
try:
    import can
except ImportError:
    sys.stderr.write("python-can missing. Install: pip3 install python-can\n")
    sys.exit(1)

def parse_csv(line: str):
    """
    Expected CSV shape (matches many ESP32 examples):
      type,format,id,length,d0,d1,d2,d3,d4,d5,d6,d7
    e.g. "Data frame,Extended,419360256,8,00,11,22,33,44,55,66,77"
    Only id,length and up to 8 data bytes are required; type/format are ignored apart from ext detection.
    """
    parts = [p.strip() for p in line.split(",")]
    if len(parts) < 4:
        raise ValueError("CSV needs at least: type,format,id,length")
    _, fmt, rid_s, dlc_s, *data_hex = parts
    # ID: allow hex or decimal
    rid_s = rid_s.replace('"', '').strip()
    if rid_s.lower().startswith("0x"):
        rid = int(rid_s, 16)
    else:
        rid = int(rid_s)

    dlc = int(dlc_s)
    if dlc < 0 or dlc > 8:
        raise ValueError("DLC out of range")
    data_hex = data_hex[:dlc] + ["00"]*(max(0, 8 - len(data_hex)))
    data = bytes(int(b, 16) for b in data_hex[:8])
    is_ext = (fmt.lower().startswith("ext")) or (rid > 0x7FF)
    return rid, data[:dlc], is_ext, False  # rtr always false for J1939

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
