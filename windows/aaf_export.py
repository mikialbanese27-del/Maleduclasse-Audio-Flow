"""Audio-only AAF export (embedded PCM), 25fps timeline with one mob slot per lane.

The playback engine remains independent. Each clip is rendered into a mono
48kHz WAV fragment for reliable embedding, including its volume and fades.
Source takes and library sounds are never altered.
"""
from __future__ import annotations
import math
import shutil
import subprocess
import tempfile
from pathlib import Path


def ffmpeg_executable():
    found=shutil.which('ffmpeg')
    if found:return found
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:raise RuntimeError('FFmpeg necessario per esportazione AAF') from exc


def arrange_lanes(tracks,clips):
    """Preserve concurrent clips using extra parallel slots instead of overlaps in AAF Sequences."""
    result=[]
    for track in tracks:
        lanes=[]
        for clip in sorted((q for q in clips if q['track_id']==track['id']),key=lambda q:(q['start'],q['id'])):
            if clip['duration']<=0:continue
            start=max(0,float(clip['start']));end=start+float(clip['duration'])
            chosen=next((lane for lane in lanes if lane[-1][1]<=start+1e-6),None)
            if chosen is None:chosen=[];lanes.append(chosen)
            chosen.append((clip,end))
        for i,lane in enumerate(lanes):result.append((f"{track['name']}"+(f' ({i+1})' if i else ''),lane))
    return result


def export_embedded_aaf(destination:Path,title,tracks,clips,source_paths):
    try:import aaf2
    except ImportError as exc:raise RuntimeError('Installa la dipendenza pyaaf2==1.7.1 per esportare AAF') from exc
    ffmpeg=ffmpeg_executable()
    destination.parent.mkdir(parents=True,exist_ok=True)
    lanes=arrange_lanes(tracks,clips)
    if not lanes:raise ValueError('La timeline non contiene audio da esportare')
    if len(clips)>180:raise ValueError('Esporta fino a 180 clip per volta in AAF')
    with tempfile.TemporaryDirectory(prefix='maf_aaf_') as temp:
        with aaf2.open(str(destination),'w') as f:
            comp=f.create.CompositionMob(str(title)[:100]);comp.usage='Usage_TopLevel'
            f.content.mobs.append(comp)
            for lane_index,(label,lane) in enumerate(lanes):
                slot=comp.create_sound_slot(25)
                slot.name=label
                current=0
                for index,(clip,_) in enumerate(lane):
                    start=max(0,round(float(clip['start'])*25))
                    frames=max(1,round(float(clip['duration'])*25))
                    if start>current:
                        slot.segment.components.append(f.create.Filler('sound',start-current))
                        current=start
                    src=Path(source_paths[clip['id']])
                    if not src.is_file():raise FileNotFoundError(f'Sorgente audio mancante: {src.name}')
                    wav=Path(temp)/f'{lane_index:03d}_{index:04d}.wav'
                    speed=max(.25,min(4.,float(clip.get('speed') or 1)))
                    filters=[]
                    if speed!=1:
                        # atempo accepts [0.5, 2.0] per stage.
                        remaining=speed
                        while remaining>2:filters.append('atempo=2');remaining/=2
                        while remaining<.5:filters.append('atempo=0.5');remaining*=2
                        filters.append(f'atempo={remaining:.6f}')
                    gain=float(clip.get('gain') or 0.)
                    if gain:filters.append(f'volume={gain:.4f}dB')
                    fade_in=min(max(0.,float(clip.get('fade_in') or 0.)),frames/25)
                    fade_out=min(max(0.,float(clip.get('fade_out') or 0.)),frames/25)
                    if fade_in:filters.append(f'afade=t=in:st=0:d={fade_in:.4f}')
                    if fade_out:filters.append(f'afade=t=out:st={max(0,frames/25-fade_out):.4f}:d={fade_out:.4f}')
                    filters.append('apad')
                    cmd=[ffmpeg,'-hide_banner','-loglevel','error','-y','-ss',str(max(0.,float(clip.get('offset') or 0.))),'-i',str(src),'-vn', '-af',','.join(filters),'-t',f'{frames/25:.6f}','-ac','1','-ar','48000','-c:a','pcm_s16le',str(wav)]
                    proc=subprocess.run(cmd,capture_output=True,timeout=120)
                    if proc.returncode!=0:raise RuntimeError('FFmpeg: '+proc.stderr.decode(errors='replace')[-350:])
                    mob=f.create.MasterMob(f'{label} {index+1}');f.content.mobs.append(mob)
                    essence_slot=mob.import_audio_essence(str(wav),25)
                    sequence_clip=mob.create_source_clip(essence_slot.slot_id,start=0,length=frames)
                    slot.segment.components.append(sequence_clip)
                    current=start+frames
    # Ensure a readable container rather than merely an .aaf extension.
    with aaf2.open(str(destination),'r') as check:
        compositions=list(check.content.compositionmobs())
        if not compositions:raise RuntimeError('AAF creato senza composizione audio')
    return destination
