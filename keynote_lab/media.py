# SPDX-License-Identifier: MPL-2.0
"""Read only the dimensions needed to author small, explicitly supplied local media.

H.264 is deliberately narrow. No media player, URI or external reference is opened.
A single page PDF is checked in memory with Apple's Core Graphics on macOS.
"""
from __future__ import annotations
from hashlib import sha1
import ctypes as ct
import math
import struct
import sys
from .wire import FormatError, Message, Record, field, ref, uvar
from .drawing import point

def boxes(blob):
    p=0
    result=[]
    while p<len(blob):
        if p+8>len(blob) or len(result)>=4096:
            raise FormatError('invalid MP4 box directory')
        n,name=struct.unpack_from('>I4s',blob,p)
        h=8
        if n==1:
            if p+16>len(blob):
                raise FormatError('missing MP4 extended size')
            n=struct.unpack_from('>Q',blob,p+8)[0]
            h=16
        if n==0:
            n=len(blob)-p
        if n<h or n>len(blob)-p:
            raise FormatError('MP4 box crosses file boundary')
        result.append((name,blob[p+h:p+n]))
        p+=n
    return result

def box(blob,tag):
    found=[v for k,v in boxes(blob) if k==tag]
    if len(found)!=1:
        raise FormatError('expected a single self-contained H.264 video track')
    return found[0]

def mp4_info(raw):
    data=memoryview(raw)
    top=boxes(data)
    if not top or top[0][0]!=b'ftyp' or not any(k==b'mdat' and len(v)>0 for k,v in top) or any(
            k in (b'moof',b'sidx') for k,v in top):
        raise FormatError('use a non-fragmented local MP4')
    moov=box(data,b'moov')
    mvhd=box(moov,b'mvhd')
    trak=box(moov,b'trak')
    tkhd=box(trak,b'tkhd')
    mdia=box(trak,b'mdia')
    minf=box(mdia,b'minf')
    desc=box(box(minf,b'stbl'),b'stsd')
    dref=box(box(minf,b'dinf'),b'dref')
    if (len(mvhd)<20 or len(tkhd)<84 or mvhd[0]!=0 or tkhd[0]!=0 or
            box(mdia,b'hdlr')[8:12]!=b'vide' or len(desc)<44 or
            desc[4:8]!=b'\x00\x00\x00\x01' or desc[12:16]!=b'avc1' or
            dref!=struct.pack('>III4sI',0,1,12,b'url ',1)):
        raise FormatError('expected an unrotated self-contained silent AVC1 MP4 with version-zero headers')
    scale,ticks=struct.unpack_from('>II',mvhd,12)
    if not scale or not 0<ticks/scale<=600:
        raise FormatError('movie must be under ten minutes')
    matrix=struct.unpack_from('>9i',tkhd,40)
    w,h=struct.unpack_from('>II',tkhd,76)
    video=struct.unpack_from('>HH',desc,40)
    if (matrix!=(65536,0,0,0,65536,0,0,0,1073741824) or
            (w,h)!=(video[0]<<16,video[1]<<16) or not all(0<n<=4096 for n in video)):
        raise FormatError('use a square-pixel, unrotated, unscaled movie up to 4096 pixels per edge')
    return (*video,ticks/scale)

def video_track(raw,w,h):
    """Measure the actual single AVC track, including its own time base and payload digest."""
    data=memoryview(raw)
    trak=box(box(data,b'moov'),b'trak')
    media=box(trak,b'mdia')
    header=box(media,b'mdhd')
    payload=box(data,b'mdat')
    if len(header)<24 or header[0]!=0 or not payload:
        raise FormatError('expected one local movie with version-zero media timing')
    scale,ticks,code=struct.unpack_from('>IIH',header,12)
    track=struct.unpack_from('>I',box(trak,b'tkhd'),12)[0]
    if not scale or not ticks or track!=1:
        raise FormatError('expected one nonempty video track numbered 1')
    language=''.join(chr(96+((code>>shift)&31)) for shift in (10,5,0))
    if not language.isascii() or not language.isalpha():
        language='und'
    # The file format records a legacy fingerprint of the mdat payload.
    digest=sha1(payload,usedforsecurity=False).hexdigest()
    info=(field(1,'vide')+field(2,track)+field(3,len(payload))+field(4,digest)
          +field(5,0)+field(6,1)+field(7,1)+field(8,ticks)+field(9,scale)
          +field(10,1)+field(11,point(w,h)))
    for k,value in enumerate((1,0,0,1,0,0,0),12):
        info+=field(k,value,1)
    return field(1,info+field(19,language))+field(2,bytes((1,0,0)))

def object_record(oid,draw,support,style,aid,w,h,path=None,film=None):
    """Write a new image/PDF or self-contained film. No prototype media is copied."""
    fields=field(1,draw)
    extra=[]
    if film is None:
        kind=3005
        resources=[aid]
        fields+=(field(3,ref(style))+field(4,point(w,h))+field(7,0)+field(9,point(w,h))
                 +field(11,ref(aid))+field(18,0)+field(19,path))
    else:
        kind=3007
        duration,poster,track=film
        resources=[poster,aid]
        extra=[([29],3,1),([23],None,0),([28],None,1)]
        fields+=(field(3,0.,5)+field(4,duration,5)+field(5,0.,5)+field(7,1.,5)
                 +field(9,0)+field(13,0)+field(14,ref(aid))+field(15,ref(poster))
                 +field(18,0)+field(19,ref(style))+field(20,point(w,h))+field(21,point(w,h))
                 +field(23,1)+field(24,0)+field(28,1)+field(29,track))
    info=Message(field(1,kind)+field(2,bytes((1,0,5)))+field(3,len(fields)))
    descriptors=[]
    for tags,mode,flag in extra+[([1,12],None,1),([1,13],None,1)]:
        entry=field(1,field(1,b''.join(map(uvar,tags))))
        if mode is not None:
            entry+=field(2,mode)
        descriptors.append(entry+field(3,flag))
    info=info.replace(4,descriptors).put(5,b''.join(map(uvar,[*support,style])))
    info=info.put(6,b''.join(map(uvar,resources)))
    return Record(Message(ref(oid)+field(2,info)),(fields,))

class Rect(ct.Structure):
    _fields_=[(x,ct.c_double) for x in ('x','y','w','h')]

def pdf_info(raw):
    if sys.platform!='darwin' or not raw.startswith(b'%PDF-') or b'%%EOF' not in raw[-1024:]:
        raise FormatError('use a local single-page PDF on macOS')
    cg=ct.CDLL('/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics')
    ptr=ct.c_void_p
    def configure(name,ret,*args):
        fn=getattr(cg,name)
        fn.restype=ret
        fn.argtypes=args
        return fn
    provider=configure('CGDataProviderCreateWithData',ptr,ptr,ptr,ct.c_size_t,ptr)
    pdf=configure('CGPDFDocumentCreateWithProvider',ptr,ptr)
    count=configure('CGPDFDocumentGetNumberOfPages',ct.c_size_t,ptr)
    locked=configure('CGPDFDocumentIsEncrypted',ct.c_bool,ptr)
    page=configure('CGPDFDocumentGetPage',ptr,ptr,ct.c_size_t)
    bounds=configure('CGPDFPageGetBoxRect',Rect,ptr,ct.c_int)
    rot=configure('CGPDFPageGetRotationAngle',ct.c_int,ptr)
    release_doc=configure('CGPDFDocumentRelease',None,ptr)
    release_data=configure('CGDataProviderRelease',None,ptr)
    buf=ct.create_string_buffer(raw)
    src=provider(None,buf,len(raw),None)
    if not src:
        raise FormatError('unable to read PDF data')
    doc=None
    try:
        doc=pdf(src)
        if not doc or locked(doc) or count(doc)!=1:
            raise FormatError('use one unprotected PDF page')
        p=page(doc,1)
        if not p or rot(p)!=0:
            raise FormatError('use an unrotated PDF')
        b=bounds(p,0)
        c=bounds(p,1)
        if ((b.x,b.y,b.w,b.h)!=(c.x,c.y,c.w,c.h) or
                not all(math.isfinite(v) and 0<v<=8192 for v in (b.w,b.h))):
            raise FormatError('expected matching media and crop boxes up to 8192 points')
        return b.w,b.h,'pdf'
    finally:
        if doc:
            release_doc(doc)
        release_data(src)
