"""Bounded Source RCON client, including fragmented/multipart responses."""
import json
import socket
import struct
import time
import uuid

class RconError(RuntimeError):
    pass

class BridgeRejected(RconError):
    """An explicit bridge reply, not proof that an arbitrary handler had no effects."""
    def __init__(self,message,code=None,outcome=None):
        super().__init__(message);self.code=code;self.outcome=outcome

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

    @staticmethod
    def _framed_command(command, marker):
        prefix = '/silent-command '
        if not command.startswith(prefix):
            raise RconError('Only /silent-command Lua requests are supported')
        lua = command[len(prefix):]
        # One command owns both its output and terminator. Never pipeline a second
        # RCON request while the first may still be queued by the game.
        return (prefix + 'local runner_ok, runner_err = pcall(function()\n' + lua +
                '\nend); if not runner_ok then rcon.print(helpers.table_to_json('
                '{ok=false,error=tostring(runner_err)})) end; rcon.print("' + marker + '")')

    def command(self, command):
        marker = '__factorio_runner_end_' + uuid.uuid4().hex + '__'
        framed = self._framed_command(command, marker)
        deadline = time.monotonic() + self.timeout
        # No automatic retries: a lost reply can follow a successful mutation.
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
            self._send(sock, 2, 2, framed)
            result = bytearray()
            terminator = marker.encode('ascii')
            for _ in range(4096):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise RconError('RCON response timed out before completion; inspect the original action ID before retrying')
                sock.settimeout(remaining)
                ident, _, body = self._read(sock)
                if ident != 2:
                    raise RconError('Unexpected RCON request identifier')
                result.extend(body)
                if len(result) > 8_388_608:
                    raise RconError('RCON response too large')
                boundary = result.find(terminator)
                if boundary >= 0:
                    return bytes(result[:boundary]).decode('utf-8').rstrip('\r\n')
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
            raise BridgeRejected(reply.get('error', 'Bridge rejected request'),reply.get('error_code'),reply.get('outcome'))
        return reply['result']
