# SPDX-License-Identifier: MPL-2.0
"""Check the timed 1080p movie exports of this project's synthetic examples."""
from __future__ import annotations
import argparse
import json
from math import sqrt
from pathlib import Path
from statistics import mean
import subprocess
import sys
from tempfile import TemporaryDirectory
from keynote_lab.verify import require
from keynote_lab.wire import FormatError
from .demo import SIZES,load

class Frames:
    def __init__(self,folder):
        self.meta=json.loads((folder/'samples.json').read_text())
        m=self.meta
        self.raw=(folder/'luma.raw').read_bytes()
        self.fps=m['fps']
        require(self.fps>0,'unknown frame rate')
        self.w=m['width']
        self.h=m['height']
        self.n=len(m['samples'])
        self.size=m['rows']*m['columns']
        require((m['columns'],m['rows'])==(128,96) and len(self.raw)==self.size*self.n,
                'unexpected sampling grid')
        require(all(abs(i/self.fps-t)<.0001 for i,t in enumerate(m['samples'])),'irregular frame timing')
    def at(self,t):
        i=round(t*self.fps)
        require(0<=i<self.n,'missing frame')
        return memoryview(self.raw)[i*self.size:(i+1)*self.size]
    def coords(self,box):
        left,top,w,h=box
        for row in range(96):
            y=int((row+.5)*self.h/96)
            if y<top or y>=top+h:
                continue
            for col in range(128):
                x=int((col+.5)*self.w/128)
                if left<=x<left+w:
                    yield row*128+col,(x-left)/w,(y-top)/h

def phase(v,t0,t1,box=None):
    """Measure brightness progression along the line between two known frame states."""
    a=v.at(t0-.25)
    b=v.at(t1+.25)
    points=list(range(v.size)) if box is None else [i for i,_,_ in v.coords(box)]
    ix=[i for i in points if abs(b[i]-a[i])>24]
    require(len(ix)>22,'no discernible change')
    # Project onto the change in luminance at each affected sample.
    den=sum((b[i]-a[i])**2 for i in ix)
    def brightness(t):
        frame=v.at(t)
        return sum((frame[i]-a[i])*(b[i]-a[i]) for i in ix)/den
    frames=[(j/v.fps,brightness(j/v.fps)) for j in range(round((t0-.1)*v.fps),round((t1+.15)*v.fps)+1)]
    values=[v for _,v in frames]
    require(max(u-v for u,v in zip(values,values[1:]))<.055,'non-monotone change')
    require(min(values)<.10 and max(values)>=.90,'incomplete change')
    start,mid,end=[next(t for t,y in frames if y>=q) for q in (.10,.50,.90)]
    steps=sum(.10<y<.90 for _,y in frames)
    require(abs(mid-(t0+t1)/2)<.085,'effect timing changed')
    if t1==t0:
        require(steps<=1 and end-start<.05,'expected a cut or Appear build')
    else:
        require(steps>(t1-t0)*v.fps*.35 and steps<(t1-t0)*v.fps*.95,'missing gradual dissolve')
    return dict(points_changed=len(ix),t10=round(start,4),t50=round(mid,4),t90=round(end,4),
                intermediate_frames=steps,mid_brightness=round(brightness((t0+t1)/2),4))

def correlation(a,b):
    ax=mean(a)
    bx=mean(b)
    n=sum((u-ax)*(v-bx) for u,v in zip(a,b))
    d=sqrt(sum((u-ax)**2 for u in a)*sum((v-bx)**2 for v in b))
    return n/d if d else 0.

def embedded(v,source,box,start):
    """Match the changing beam inside the actual movie frame to the supplied clip.

    Suppress all static scene brightness by subtracting the temporal mean at each
    point. A poster or movement elsewhere on the slide cannot pass this test.
    """
    points=[(i,int(y*96)*128+int(x*128)) for i,x,y in v.coords(box)
            if .02<x<.53 and .08<y<.62]
    require(len(points)>=30,'movie region too small')
    actual=[]
    expected=[]
    for j in range(24):
        a=v.at(start+(j+.5)/6)
        b=source.at((j+.5)/6)
        actual.append([a[i] for i,_ in points])
        expected.append([b[i] for _,i in points])
    def centered(values):
        return [u-avg for row in zip(*values) for avg in [mean(row)] for u in row]
    corr=correlation(centered(actual),centered(expected))
    require(corr>.9,'rendered motion differs from the source beam')
    def change(t):
        a,b=v.at(t),v.at(t+.1)
        return mean(abs(a[i]-b[i]) for i,_ in points)
    active=[change(start+i/10) for i in range(1,39)]
    before=mean(change(start-i/10) for i in range(3,11))
    after=mean(change(start+4+i/10) for i in range(2,10))
    require(min(mean(active[:10]),mean(active[-10:]))>max(before,after)*4+.2,'clip timing mismatch')
    return dict(source_frames=source.n,source_seconds=source.meta['duration'],motion_correlation=round(corr,4),
                beam_samples=len(points)*24,mean_difference_before=round(before,4),
                mean_difference_playing=round(mean(active),4),mean_difference_after=round(after,4))

def watch_motion(v,spec,source):
    require(v.fps==30 and v.n==1298,'unexpected movie dimensions or duration')
    result=dict(frame_size=[v.w,v.h],frames=v.n,fps=v.fps,duration=round(v.meta['duration'],5))
    # Keynote Self-Playing Export. Five seconds per slide and two before each build.
    cover=spec['slides'][0]['transition']['seconds']
    plan=spec['slides'][2]
    beam=5+cover+5+2
    phrase=beam+2
    revealed=phrase+plan['builds'][1]['seconds']
    leaving=revealed+5
    film=leaving+plan['transition']['seconds']
    result['cover_dissolve']=phase(v,5,5+cover)
    result['beam_appear']=phase(v,beam,beam,plan['objects'][3]['box'])
    result['text_dissolve']=phase(v,phrase,revealed,plan['objects'][11]['box'])
    result['second_dissolve']=phase(v,leaving,film)
    result['movie']=embedded(v,source,spec['slides'][3]['objects'][0]['box'],film+2)
    return result

def signal_motion(v,spec):
    require(v.fps==30 and v.n==622,'unexpected signal movie')
    # Wipe and Grid are spatial effects. A single mean-brightness curve is insufficient.
    wipe=phase(v,5,6.2)
    def bands(t):
        frame=v.at(t)
        return [round(mean(frame[i] for i,x,y in v.coords([0,0,v.w,v.h]) if
                           abs(x-center)<.024 and .87<y<.98),2) for center in (.12,.37,.63,.88)]
    samples=[bands(t) for t in (4.8,5.3,5.6,5.9,6.4)]
    require(all(all(x<60 for x in row[:j]) and all(x>220 for x in row[j:])
                for j,row in enumerate(samples)),'Wipe does not proceed from left to right')
    west=spec['slides'][1]['objects'][7]['box']
    east=spec['slides'][1]['objects'][8]['box']
    exit_stats=phase(v,8.2,9.7,west)
    def inner(box):
        return [i for i,x,y in v.coords(box) if (x-.5)**2+(y-.5)**2<.16]
    def level(box,t):
        frame=v.at(t)
        ix=inner(box)
        require(len(ix)>16,'lamp region too small')
        return mean(frame[i] for i in ix)
    require(level(west,8)-level(west,10)>170,'west lamp failed to fade')
    east_values=[level(east,t/30) for t in range(240,301)]
    require(min(east_values)>194 and max(east_values)-min(east_values)<4,'east lamp changed')
    # Grid makes moving panels with black gutters. Both outer static scenes have no black.
    gap=lambda t:sum(value<10 for value in v.at(t))
    frame_numbers=[j for j in range(14*30,16*30) if gap(j/30)>200]
    require(len(frame_numbers)>=20 and 14.7<min(frame_numbers)/30<14.9
            and 15.5<max(frame_numbers)/30<15.75 and
            not gap(14.6) and not gap(15.8),'expected Grid gutters during second transition')
    mids=v.at(15.2)
    require(sum(x>214 for x in mids)>4000 and sum(20<x<70 for x in mids)>3500
            and gap(15.2)>600 and mean(v.at(15.8))>220,'expected tiled scene change')
    return dict(frames=v.n,fps=v.fps,size=[v.w,v.h],seconds=round(v.meta['duration'],5),
                wipe=wipe,wipe_luminance_bands=samples,exit=exit_stats,
                east_lamp_variation_8bit=round(max(east_values)-min(east_values),5),
                grid_gutter_frames=len(frame_numbers),grid_first_gutter=round(min(frame_numbers)/30,4),
                grid_last_gutter=round(max(frame_numbers)/30,4))

def scaled_spec(name,video):
    """Map document points to Keynote's 1080p export without changing proportions."""
    spec=load(name)
    w,h=spec['size']
    require(video.h==1080 and video.w*h==video.h*w,'use a 1080p export with the original aspect ratio')
    scale=video.h/h
    for slide in spec['slides']:
        for obj in slide.get('objects',[]):
            if 'box' in obj:
                obj['box']=[value*scale for value in obj['box']]
    return spec

def verify(direct,after,formats,media):
    jobs=['signal-'+fmt for fmt in formats]
    if media:
        jobs+=['watch-'+fmt for fmt in formats]
    paths={name:after/(name+'.mov') for name in jobs}
    if media:
        paths['source']=direct/'Art'/'Sweep.mp4'
    for path in paths.values():
        require(path.is_file() and not path.is_symlink() and 0<path.stat().st_size<=256*1024**2,
                'expected a local test movie, up to 256 MiB, named '+path.name)
    require(sys.platform=='darwin' and Path('/usr/bin/swiftc').is_file(),
            'movie checks require a Mac with Swift command line tools')
    helper=Path(__file__).with_name('movie_samples.swift')
    with TemporaryDirectory(prefix='keynote-film-check-') as scratch:
        folder=Path(scratch)
        exe=folder/'movie_samples'
        subprocess.run(['/usr/bin/swiftc','-O','-suppress-warnings',str(helper),'-o',str(exe)],
                       check=True,timeout=180)
        def decode(name):
            out=folder/name
            subprocess.run([str(exe),str(paths[name].resolve()),str(out)],check=True,timeout=120)
            return Frames(out)
        if media:
            source=decode('source')
            require((source.w,source.h,source.n,source.fps)==(768,432,96,24),'unexpected source clip')
        for name in jobs:
            video=decode(name)
            spec=scaled_spec(name,video)
            if name.startswith('signal-'):
                stats=signal_motion(video,spec)
            else:
                stats=watch_motion(video,spec,source)
            print(name,json.dumps(stats,sort_keys=True),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('direct',type=Path,help='folder generated by tools.demo')
    p.add_argument('after',type=Path,help='folder of local Keynote movie exports')
    p.add_argument('--size',choices=('both',*SIZES),default='both')
    p.add_argument('--media',action='store_true',help='also verify the harbor and its embedded clip')
    args=p.parse_args()
    try:
        verify(args.direct,args.after,tuple(SIZES) if args.size=='both' else [args.size],args.media)
    except (OSError,FormatError,subprocess.SubprocessError) as exc:
        p.exit(1,f'Movie check failed — {exc}\n')

if __name__=='__main__':
    main()
