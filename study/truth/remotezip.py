# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Read a zip on a web server without fetching it whole: its directory, or single members, by byte ranges."""
import io
import sys
import time
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException


class Remote(io.RawIOBase):
    streams = 1

    def __init__(self, url, block=1 << 20, streams=1):
        self.streams = streams
        self.url, self.pos, self.block, self.cache = url, 0, block, {}
        with self._open("bytes=0-0") as u:
            if u.status != 206:
                raise OSError("the server does not serve ranges")
            self.size = int(u.headers["Content-Range"].split("/")[1])

    def _open(self, rng):
        r = urllib.request.Request(self.url, headers={"User-Agent": "research-download/1.0", "Range": rng})
        for k in range(8):
            try:
                return urllib.request.urlopen(r, timeout=120)
            except OSError:
                if k == 7:
                    raise
                time.sleep(5 * (k + 1))

    def _range(self, a, b):
        """Bytes a to b, asked for again when the answer breaks off. Several streams share a long range."""
        n = -(-(b + 1 - a) // self.streams)
        if self.streams > 1 and n >= 1 << 20:
            with ThreadPoolExecutor(self.streams) as ex:
                return b"".join(ex.map(self._piece, range(a, b + 1, n), [min(b, i + n - 1) for i in range(a, b + 1, n)]))
        return self._piece(a, b)

    def _piece(self, a, b):
        for k in range(12):
            try:
                with self._open(f"bytes={a}-{b}") as u:
                    data = u.read()
                if len(data) == b + 1 - a:
                    return data
            except (OSError, HTTPException):                # a cut answer (IncompleteRead) is not an OSError
                pass
            time.sleep(min(60, 5 * (k + 1)))
        raise OSError(f"gave up on bytes {a}-{b}")

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, o, w=0):
        self.pos = o if w == 0 else self.pos + o if w == 1 else self.size + o
        return self.pos

    def read(self, n=-1):
        n = self.size - self.pos if n < 0 else min(n, self.size - self.pos)
        if n <= 0:
            return b""
        out = b""
        while n:
            k = self.pos // self.block
            if k not in self.cache:
                a = k * self.block
                many = -(-n // self.block) + 1 if n > 4 * self.block else 1         # whole blocks only
                b = min(self.size, a + many * self.block) - 1
                data = self._range(a, b)
                if len(self.cache) > 256:
                    self.cache.clear()
                for i in range(0, len(data), self.block):
                    self.cache[k + i // self.block] = data[i:i + self.block]
            d = self.cache[k][self.pos - k * self.block:][:n]
            out += d
            self.pos += len(d)
            n -= len(d)
        return out

    def member(self, info):
        """Load one member's bytes with a single request, so that ZipFile.read(info) then costs none."""
        a = info.header_offset // self.block
        end = min(self.size, info.header_offset + info.compress_size + (1 << 16))
        b = (end - 1) // self.block
        if all(k in self.cache for k in range(a, b + 1)):
            return
        data = self._range(a * self.block, min(self.size, (b + 1) * self.block) - 1)
        self.cache = {a + i // self.block: data[i:i + self.block] for i in range(0, len(data), self.block)}

    def readinto(self, b):
        d = self.read(len(b))
        b[:len(d)] = d
        return len(d)


if __name__ == "__main__":
    for i in zipfile.ZipFile(Remote(sys.argv[1])).infolist():
        print(i.file_size, i.compress_size, i.filename, sep="\t")
