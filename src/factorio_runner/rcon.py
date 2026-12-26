"""Bounded Source RCON client, including fragmented/multipart responses."""
import json
import socket
import struct

class RconError(RuntimeError):
    pass

class Rcon:
    def __init__(self, host, port, password, timeout=10):
        self.host, self.port, self.password, self.timeout = host, port, password, timeout

    @staticmethod
    def _send(sock, ident, kind, body):
        payload = struct.pack('<ii', ident, kind) + body.encode() + b'\0\0'
        sock.sendall(struct.pack('<i', len(payload)) + payload)

    @staticmethod
    def _read_exact(sock, size):
        result = bytearray()
        while len(result) < size:
            part = sock.recv(size - len(result))
            if not part:
                raise RconError('RCON closed before a complete response')
            result.extend(part)
        return bytes(result)

    @classmethod
    def _read(cls, sock):
        size = struct.unpack('<i', cls._read_exact(sock, 4))[0]
        if not 10 <= size <= 4_194_304:
            raise RconError('Invalid RCON frame size')
        data = cls._read_exact(sock, size)
        if data[-2:] != b'\0\0':
            raise RconError('Invalid RCON terminator')
        ident, kind = struct.unpack('<ii', data[:8])
        return ident, kind, data[8:-2]

    def command(self, command):
        # Never automatically retry a command after an uncertain transport outcome.
        with socket.create_connection((self.host, self.port), self.timeout) as sock:
            sock.settimeout(self.timeout)
            self._send(sock, 1, 3, self.password)
            for _ in range(4):
                ident, kind, _ = self._read(sock)
                if ident == -1:
                    raise RconError('RCON authentication failed')
                if ident == 1 and kind == 2:
                    break
            else:
                raise RconError('Missing RCON authentication acknowledgement')
            self._send(sock, 2, 2, command)
            # Factorio processes commands in order. A second command is an end marker.
            self._send(sock, 3, 2, '/silent-command rcon.print("runner-end")')
            parts, size = [], 0
            for _ in range(4096):
                ident, _, body = self._read(sock)
                if ident == 3:
                    return b''.join(parts).decode('utf-8')
                if ident != 2:
                    raise RconError('Unexpected RCON request identifier')
                size += len(body)
                if size > 8_388_608:
                    raise RconError('RCON response too large')
                parts.append(body)
            raise RconError('Too many RCON packets')

    def call(self, request):
        # A Lua quoted string, not executable agent-provided Lua.
        payload = json.dumps(request, ensure_ascii=True, separators=(',', ':'), allow_nan=False)
        quoted = '"' + payload.replace('\\', '\\\\').replace('"', '\\"') + '"'
        result = self.command('/silent-command rcon.print(remote.call("factorio_runner", "request", ' + quoted + '))')
        try:
            reply = json.loads(result.strip())
        except (ValueError, TypeError) as exc:
            raise RconError('Bridge did not return JSON; check mod/version/server log') from exc
        if not reply.get('ok'):
            raise RconError(reply.get('error', 'Bridge rejected request'))
        return reply['result']
