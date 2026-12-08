"""Authenticated discovery of the paired Windows instance on a private LAN."""
import hashlib
import hmac
import socket

from sync_api import pairing_key

PREFIX = b'MAF1:'


def serve():
    key = pairing_key().encode('utf-8')
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as listener:
        listener.bind(('0.0.0.0', 18767))
        while True:
            message, address = listener.recvfrom(128)
            if len(message) != 37 or not message.startswith(PREFIX):
                continue
            signature = hmac.new(key, message, hashlib.sha256).digest()
            listener.sendto(signature, address)
