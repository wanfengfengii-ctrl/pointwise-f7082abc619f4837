import base64
import binascii
import hashlib
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path

from project import Problem, fields


IMAGE_TABLE = '''CREATE TABLE IF NOT EXISTS images (
    digest TEXT PRIMARY KEY,
    media_type TEXT NOT NULL,
    content BLOB NOT NULL
)'''
PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'
MAX_FILE_BYTES = 1024 * 1024
MAX_SIDE = 1024


@dataclass(frozen=True)
class ImageAsset:
    digest: str
    media_type: str
    content: bytes


def _chunk(name, data):
    return struct.pack('>I', len(data)) + name + data + struct.pack('>I', zlib.crc32(name + data))


def _read_chunks(raw):
    offset = len(PNG_SIGNATURE)
    while offset + 12 <= len(raw):
        size, name = struct.unpack_from('>I4s', raw, offset)
        end = offset + size + 12
        if end > len(raw) or not name.isalpha() or not name[2:3].isupper():
            break
        data = raw[offset + 8:end - 4]
        if zlib.crc32(name + data) != struct.unpack_from('>I', raw, end - 4)[0]:
            raise Problem(422, 'PNG 图面校验失败')
        yield name, data
        offset = end
        if name == b'IEND':
            if offset != len(raw):
                raise Problem(422, 'PNG 结束块之后存在额外数据')
            return
    raise Problem(422, 'PNG 图面不完整')


def validate_image(raw):
    if not isinstance(raw, bytes) or len(raw) > MAX_FILE_BYTES or not raw.startswith(PNG_SIGNATURE):
        raise Problem(422, '需要不超过 1 MiB 的 PNG 图面')
    chunks = _read_chunks(raw)
    name, header = next(chunks)
    if name != b'IHDR' or len(header) != 13:
        raise Problem(422, 'PNG 图面头无效')
    width, height, depth, color, compression, filtering, interlace = struct.unpack('>IIBBBBB', header)
    channels = {0: 1, 2: 3, 4: 2, 6: 4}.get(color)
    if (not 1 <= width <= MAX_SIDE or not 1 <= height <= MAX_SIDE or
            depth != 8 or channels is None or compression or filtering or interlace):
        raise Problem(422, '图面须为不超过 1024 像素边长的 8 位非交错灰度或真彩 PNG')
    compressed = bytearray()
    after_data = False
    for name, data in chunks:
        if name == b'IDAT':
            if after_data:
                raise Problem(422, 'PNG 像素块不连续')
            compressed.extend(data)
        elif name == b'IEND':
            if data or not compressed:
                raise Problem(422, 'PNG 缺少完整像素数据')
        elif name in (b'tRNS', b'acTL', b'fcTL', b'fdAT') or name[:1].isupper():
            raise Problem(422, 'PNG 含不支持的图面块')
        elif compressed:
            after_data = True
    stride = width * channels + 1
    size = stride * height
    inflater = zlib.decompressobj()
    try:
        pixels = inflater.decompress(compressed, size + 1)
    except zlib.error as exc:
        raise Problem(422, 'PNG 像素流无效') from exc
    if (len(pixels) != size or not inflater.eof or inflater.unused_data or
            any(pixels[offset] > 4 for offset in range(0, size, stride))):
        raise Problem(422, 'PNG 像素行与图面尺寸不符')
    content = PNG_SIGNATURE + _chunk(b'IHDR', header) + _chunk(b'IDAT', bytes(compressed)) + _chunk(b'IEND', b'')
    return ImageAsset(hashlib.sha256(content).hexdigest(), 'image/png', content)


def store_image(connection, asset):
    connection.execute('INSERT INTO images VALUES (?, ?, ?) ON CONFLICT(digest) DO NOTHING',
                       (asset.digest, asset.media_type, asset.content))
    return asset.digest


def load_image(connection, digest):
    row = connection.execute('SELECT * FROM images WHERE digest = ?', (digest,)).fetchone()
    if row is None:
        raise Problem(404, '图面不存在')
    return ImageAsset(**dict(row))


def encode_image(asset):
    return {'media_type': asset.media_type, 'base64': base64.b64encode(asset.content).decode('ascii')}


def _base64_bytes(value):
    if not isinstance(value, (bytes, str)) or len(value) > 4 * ((MAX_FILE_BYTES + 2) // 3):
        raise Problem(422, '图面载荷无效')
    try:
        return base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise Problem(422, '图面编码无效') from exc


def decode_image(value):
    fields(value, 'media_type base64', '图面')
    if value['media_type'] != 'image/png':
        raise Problem(422, '图面类型无效')
    return validate_image(_base64_bytes(value['base64']))


def read_image_file(path):
    path = Path(path)
    limit = 4 * ((MAX_FILE_BYTES + 2) // 3) + 3 if path.suffix == '.b64' else MAX_FILE_BYTES
    try:
        with path.open('rb') as source:
            raw = source.read(limit + 1)
    except OSError as exc:
        raise Problem(422, '无法读取图面文件') from exc
    if len(raw) > limit:
        raise Problem(422, '图面文件太大')
    return _base64_bytes(raw.strip()) if path.suffix == '.b64' else raw
