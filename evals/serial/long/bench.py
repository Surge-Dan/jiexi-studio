from pathlib import Path
import sys,tempfile,time,statistics,subprocess,contextlib,io,shutil
root=Path(__file__).resolve().parents[3]
sys.path[:0]=[str(root/'scripts'),str(root/'evals/serial')]
import project,serial,series_memory as sm,replay,preview
def timed(fn,n=3):
    a=[]
    for _ in range(n):
        t=time.perf_counter();fn();a.append(time.perf_counter()-t)
    return round(statistics.median(a)*1000,2)
with tempfile.TemporaryDirectory() as tmp:
    p=Path(tmp)
    with contextlib.redirect_stdout(io.StringIO()):
        s=replay.final_cut(replay.build(p/'real.db'))
    ep=s['episodes'][2]
    for change in [dict(text=ep['text']+'\n陆淮开箱，当众烧毁供状原件。'),dict(set={**ep['set'],'原件状态':'已销毁'})]:
        print(sm.revise(s,dict(ep,**change)))
    for text in ['苏云绮：哈哈哈。','苏云绮（低声）：这件事情归根结底还是要靠我们自己来解决才行。','苏云绮：这件事情归根结底还是要靠我们自己来解决才行。']:
        print(text,sm.drift(text,sm.profile(s['samples'])))
    d=dict(title='trial',items=[],serial=dict(author='A',samples=[],episodes=[]))
    db=p/'test.db'
    for i in range(1,241):
        e=dict(episode=i,summary=str(i),text='她推开门。'*120,causes=[i-1] if i>1 else [],learn={f'甲@证据{i}':'亲见',f'乙@证据{i}':'转告'},set={f'纸{i}':'留置'})
        serial.append(d,e);project.save(db,d,i-1);project.confirm(db,i)
        if i in (30,60,120,240):
            def read():return sm.replay(project.read(db,confirmed=True)['project']['serial'])
            print(i,'db MB',round(db.stat().st_size/1e6,2),'snapshot KB',len(project.encode(d).encode())//1000,'next ms',timed(read,7),'chars',len(project.encode(read())),len(project.encode(sm.focus(read(),['甲']))))
    ff=shutil.which('ffmpeg')
    subprocess.run([ff,'-v','error','-f','lavfi','-i','testsrc2=size=360x640:rate=25','-t','12',str(p/'a.mp4')],check=True)
    for n in [1,12,60]:
        rows=[dict(shot='S',track='video',path='a.mp4',start_ms=i*12000//n,end_ms=(i+1)*12000//n,source_ms=i*12000//n) for i in range(n)]
        data=dict(title='film',items=[dict(id='S',kind='shot')],timeline=rows)
        project.validate(data)
        def render():
            out=p/'out.mp4'
            cmd,_=preview.build_command(data,p,ff,out,360,640,final=True)
            preview.run_render(cmd,p)
            print(subprocess.check_output(['ffprobe','-v','error','-show_entries','stream=nb_frames','-of','csv=p=0',str(out)]).strip(),end=' ')
            out.unlink()
        print(n,'check ms',timed(lambda:preview.check_source_ranges(data,p,ff)),'render ms',timed(render))
