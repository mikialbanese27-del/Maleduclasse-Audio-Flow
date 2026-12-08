"""Regression: screenplay event order, durations, automatic reflow, manual edits."""
import importlib, os, sqlite3, sys, wave, struct
from pathlib import Path

def test_pause_sfx_line_order_and_manual_clip_preservation(tmp_path, monkeypatch):
    monkeypatch.setenv('MAF_DATA_DIR',str(tmp_path/'database'))
    sys.modules.pop('v2',None)
    import v2
    importlib.reload(v2)
    actor=v2.add_actor(v2.Name(name='Doppiatore Uno'))
    character=v2.add_character(v2.CharacterNew(name='Mario',actor_id=actor['id']))
    pid=v2.create_project(v2.ProjectNew(title='Test cronologia'))['project_id']
    file=tmp_path/'whoosh.wav'
    with wave.open(str(file),'wb') as wav:
        wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(8000)
        wav.writeframes(struct.pack('<h',0)*8000)
    with v2.db() as db:
        soundid=v2.uid();db.execute('INSERT INTO sounds(id,name,path,kind,tag,created,duration) VALUES(?,?,?,?,?,?,?)',(soundid,'transizione whoosh (13)',str(file),'sfx','whoosh_13',v2.now(),1.))
    script='@Mario\nBattuta uno\n\n/sfx whoosh_13\n/pausa 20 secondi\n\n@Mario\nBattuta due'
    result=v2.script_save(pid,v2.ScriptData(text=script))
    assert result['timeline']['inserted']==1
    with v2.db() as c:
        rows=v2.allrows(c,'SELECT start,duration FROM script_slots WHERE project_id=? ORDER BY start',(pid,))
        sound=v2.get(c,'SELECT start,duration FROM clips WHERE project_id=? AND source_type="sound"',(pid,))
        assert len(rows)==2
        assert abs(rows[0]['start']-0)<0.01
        # Estimated first line 1.2s + 0.25 gap; 1s SFX; 20s pause.
        assert rows[1]['start'] >= 22.4
        assert sound['start']>0
        assert rows[1]['start']>=sound['start']+sound['duration']+20
        first=v2.get(c,'SELECT id FROM lines WHERE project_id=? AND text=?',(pid,'Battuta uno'))
        second=v2.get(c,'SELECT id FROM lines WHERE project_id=? AND text=?',(pid,'Battuta due'))
        for line,take_name in ((first,'first'),(second,'second')):
            tid=v2.uid();c.execute('INSERT INTO takes(id,line_id,name,path,origin,provisional,preferred,created,duration) VALUES(?,?,?,?,?,?,?,?,?)',(tid,line['id'],take_name,str(file),'imported',0,0,v2.now(),2.))
    res=v2.assemble(pid);assert res['inserted']==2
    with v2.db() as c:
        voices=v2.allrows(c,'SELECT * FROM clips WHERE source_type="take" AND project_id=? ORDER BY start',(pid,))
        assert len(voices)==2
        assert voices[1]['start']>=voices[0]['start']+voices[0]['duration']+20
        # Manual edit is never overwritten by regeneration.
        c.execute('UPDATE clips SET start=33,manual=1 WHERE id=?',(voices[0]['id'],))
    v2.assemble(pid)
    with v2.db() as c:
        manual=v2.get(c,'SELECT start FROM clips WHERE id=?',(voices[0]['id'],))
        assert manual['start']==33
    # Change pause to a longer duration: automatically update script slots and unedited clips.
    v2.script_save(pid,v2.ScriptData(text=script.replace('20 secondi','25 secondi')))
    with v2.db() as c:
        voices=v2.allrows(c,'SELECT * FROM clips WHERE source_type="take" AND project_id=? ORDER BY start',(pid,))
        assert max(v['start'] for v in voices)>=27

def test_aaf_lane_plan_preserves_overlaps_without_mutating_clips():
    from aaf_export import arrange_lanes
    tracks=[{'id':'voice','name':'Voce','kind':'voice'}]
    clips=[{'id':'a','track_id':'voice','start':0.0,'duration':2},
           {'id':'b','track_id':'voice','start':1.5,'duration':1.0},
           {'id':'c','track_id':'voice','start':3.0,'duration':1.0}]
    lanes=arrange_lanes(tracks,clips)
    assert len(lanes)==2
    assert [r['id'] for r,_ in lanes[0][1]]==['a','c']
    assert [r['id'] for r,_ in lanes[1][1]]==['b']


def test_actor_rename_endpoint_available(tmp_path,monkeypatch):
    monkeypatch.setenv('MAF_DATA_DIR',str(tmp_path/'rename'))
    import v2
    a=v2.add_actor(v2.Name(name='Old Actor'))
    renamed=v2.rename_actor(a['id'],v2.Name(name='New Actor'))
    assert renamed['name']=='New Actor'
    with v2.db() as c: assert v2.get(c,'SELECT name FROM actors WHERE id=?',(a['id'],))['name']=='New Actor'
