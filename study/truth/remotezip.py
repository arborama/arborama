# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Read a zip on a web server without fetching it whole: its directory, or single members, by byte ranges."""
import io
import sys
import time
import urllib.request
import zipfile


class Remote(io.RawIOBase):
    def __init__(self, url, block=1 << 20):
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
                b = min(self.size, a + max(self.block, n if n > 4 * self.block else 0)) - 1
                with self._open(f"bytes={a}-{b}") as u:
                    data = u.read()
                if len(self.cache) > 32:
                    self.cache.clear()
                for i in range(0, len(data), self.block):
                    self.cache[k + i // self.block] = data[i:i + self.block]
            d = self.cache[k][self.pos - k * self.block:][:n]
            out += d
            self.pos += len(d)
            n -= len(d)
        return out

    def readinto(self, b):
        d = self.read(len(b))
        b[:len(d)] = d
        return len(d)


if __name__ == "__main__":
    for i in zipfile.ZipFile(Remote(sys.argv[1])).infolist():
        print(i.file_size, i.compress_size, i.filename, sep="\t")
