"""Bounded static RGB/RGBA PNG validation. No network, filesystem or image metadata."""
import struct
import zlib

MAX_BYTES=2*1024*1024
MAX_DIM=1200
SIGNATURE=b'\x89PNG\r\n\x1a\n'


def chunk(kind,data):
    return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data))


def normalize_png(data):
    if len(data)>MAX_BYTES or not data.startswith(SIGNATURE):
        raise ValueError('Invalid PNG size or signature.')
    pos=8; header=None; parts=[]; ended=False; after_data=False; chunks=0
    while pos<len(data):
        chunks+=1
        if chunks>256: raise ValueError('Too many PNG chunks.')
        if pos+12>len(data): raise ValueError('Truncated PNG.')
        size=struct.unpack_from('>I',data,pos)[0]; kind=data[pos+4:pos+8]; end=pos+12+size
        if end>len(data): raise ValueError('Truncated PNG chunk.')
        body=data[pos+8:end-4]
        if zlib.crc32(kind+body)!=struct.unpack_from('>I',data,end-4)[0]: raise ValueError('Invalid PNG checksum.')
        if header is None:
            if kind!=b'IHDR' or size!=13: raise ValueError('Invalid PNG header.')
            w,h,depth,color,compression,filtering,interlace=struct.unpack('>IIBBBBB',body)
            if not (1<=w<=MAX_DIM and 1<=h<=MAX_DIM and depth==8 and color in (2,6) and compression==filtering==interlace==0):
                raise ValueError('Use non-interlaced 8-bit RGB/RGBA PNG up to 1200 pixels per side.')
            header=body; stride=w*(3 if color==2 else 4)+1
        elif kind==b'IDAT':
            if after_data: raise ValueError('Non-contiguous PNG data.')
            parts.append(body)
        elif kind==b'IEND':
            if size or not parts or end!=len(data): raise ValueError('Invalid PNG ending.')
            ended=True; break
        else:
            if parts: after_data=True
            # No animation, palettes, color-key transparency or unknown critical chunks.
            if kind in (b'acTL',b'fcTL',b'fdAT',b'tRNS') or not (kind[0]&32):
                raise ValueError('Unsupported PNG chunk.')
        pos=end
    if not ended: raise ValueError('Incomplete PNG.')
    expected=stride*h
    try:
        decoder=zlib.decompressobj(); pixels=decoder.decompress(b''.join(parts),expected+1)
    except zlib.error as exc: raise ValueError('Invalid PNG compressed data.') from exc
    if len(pixels)!=expected or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail or any(pixels[i]>4 for i in range(0,expected,stride)):
        raise ValueError('Invalid PNG pixel stream.')
    normalized=SIGNATURE+chunk(b'IHDR',header)+chunk(b'IDAT',zlib.compress(pixels,6))+chunk(b'IEND',b'')
    if len(normalized)>MAX_BYTES: raise ValueError('Normalized PNG exceeds size limit.')
    return normalized
