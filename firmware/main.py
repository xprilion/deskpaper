"""
ESP32-S3 e-Paper Display Server

Connects to WiFi and runs a tiny HTTP server.
Accepts image data via POST and displays it on the e-paper.

Endpoints:
  POST /display  - Send 15000 raw bytes (400x300 1-bit), displays on e-paper
  POST /clear    - Clear display to white
  GET  /status   - Returns JSON status
"""

import network
import socket
import time
import gc

from epd4in2_v2 import EPD
from config import WIFI_SSID, WIFI_PASSWORD

EXPECTED_SIZE = 400 * 300 // 8  # 15000 bytes


def connect_wifi():
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    if wlan.isconnected():
        print("Already connected:", wlan.ifconfig())
        return wlan

    print("Connecting to WiFi:", WIFI_SSID)
    wlan.connect(WIFI_SSID, WIFI_PASSWORD)

    for _ in range(30):
        if wlan.isconnected():
            break
        time.sleep(1)
        print(".", end="")

    if not wlan.isconnected():
        print("\nWiFi connection failed!")
        raise RuntimeError("WiFi connection failed")

    ip = wlan.ifconfig()[0]
    print("\nConnected! IP:", ip)
    return wlan


def parse_request(client):
    """Parse an HTTP request. Returns (method, path, content_length, client)."""
    request_line = client.readline()
    if not request_line:
        return None, None, 0

    parts = request_line.decode().strip().split(" ")
    if len(parts) < 2:
        return None, None, 0

    method = parts[0]
    path = parts[1]
    content_length = 0

    # Read headers
    while True:
        line = client.readline()
        if not line or line == b"\r\n":
            break
        header = line.decode().strip().lower()
        if header.startswith("content-length:"):
            content_length = int(header.split(":")[1].strip())

    return method, path, content_length


def read_body(client, content_length):
    """Read exactly content_length bytes from the client socket."""
    buf = bytearray(content_length)
    mv = memoryview(buf)
    received = 0
    while received < content_length:
        chunk = client.readinto(mv[received:])
        if chunk is None or chunk == 0:
            time.sleep_ms(10)
            continue
        received += chunk
    return buf


def send_response(client, status, content_type, body):
    client.write("HTTP/1.1 {}\r\n".format(status).encode())
    client.write("Content-Type: {}\r\n".format(content_type).encode())
    client.write("Content-Length: {}\r\n".format(len(body)).encode())
    client.write(b"Connection: close\r\n")
    client.write(b"\r\n")
    client.write(body.encode() if isinstance(body, str) else body)


def run_server(epd):
    wlan = connect_wifi()
    ip = wlan.ifconfig()[0]

    addr = socket.getaddrinfo("0.0.0.0", 80)[0][-1]
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(addr)
    s.listen(2)
    print("HTTP server listening on http://{}:80".format(ip))

    while True:
        client, remote = s.accept()
        try:
            client.settimeout(30)
            method, path, content_length = parse_request(client)

            if method is None:
                client.close()
                continue

            print("{} {} ({} bytes) from {}".format(method, path, content_length, remote))

            if method == "GET" and path == "/status":
                body = '{{"status":"ok","ip":"{}","display":"400x300 1-bit","size":{}}}'.format(
                    ip, EXPECTED_SIZE
                )
                send_response(client, "200 OK", "application/json", body)

            elif method == "POST" and path == "/display":
                if content_length != EXPECTED_SIZE:
                    send_response(
                        client,
                        "400 Bad Request",
                        "text/plain",
                        "Expected {} bytes, got {}".format(EXPECTED_SIZE, content_length),
                    )
                else:
                    buf = read_body(client, content_length)
                    send_response(client, "200 OK", "text/plain", "Displaying image...")
                    client.close()
                    client = None
                    gc.collect()
                    print("Received image, updating display...")
                    epd.init()
                    epd.display(buf)
                    epd.sleep()
                    print("Display updated.")

            elif method == "POST" and path == "/clear":
                send_response(client, "200 OK", "text/plain", "Clearing display...")
                client.close()
                client = None
                gc.collect()
                print("Clearing display...")
                epd.init()
                epd.clear()
                epd.sleep()
                print("Display cleared.")

            else:
                send_response(client, "404 Not Found", "text/plain", "Not found")

        except Exception as e:
            print("Error:", e)
            try:
                send_response(client, "500 Internal Server Error", "text/plain", str(e))
            except:
                pass
        finally:
            if client:
                client.close()
            gc.collect()


def main():
    print("=== desk-paper display server ===")
    print("Initializing e-paper...")
    epd = EPD()
    epd.init()
    epd.clear()
    epd.sleep()
    print("Display ready.")
    run_server(epd)


main()
