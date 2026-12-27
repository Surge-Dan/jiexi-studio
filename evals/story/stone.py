from pathlib import Path
import sys,re
sys.dont_write_bytecode=True
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root/'stone'/'scripts'))
import series_memory as sm
rows=(root/'task.md').read_text(encoding='utf-8-sig').splitlines()
samples=[]
choices=[]
for i,(old,new,why) in enumerate([
('最后才公布退赛','先让观众看见退报名费，再让队友误会她拿了奖金','喜欢观众先懂，人物晚一步，误会要花代价'),
('老裁缝鼓励她走','裁缝拆下自己的店招给女儿垫车轮，赶不上自己开张','配角也要有今天非办不可的事'),
('第三场查账','封店、两人默默分最后一碗面，接着一个人推车出去叫卖','喜欢压力后留白，再由另一个人接手')],1):
    src=f'task.md 模拟定稿{i}'
    samples.append(dict(source=src,status='accepted',original=old,text=new,why=why))
    choices.append(dict(source=src,who='全剧',rule=why,decision='keep'))
for i,(first,second,key,value,token) in enumerate([
('鹿鸣于找笔迹证据','鹿鸣于继续找笔迹证据','展签','署名表姐','鹿鸣于@画要装车义卖'),
('大人劝女儿换新衣','换个大人劝，女儿仍不换','新衣','女儿不肯换','蔡晓艳@厂里拍全家福'),
('试录家书','再试录家书','磁带','剩十秒','记者@小玉壶要托他带话')],1):
    # 按题面摘要回放，场次暂代集号，不补写前情台词
    eps=[dict(episode=1,text=first,summary=first,learn={token:rows[i]}),
         dict(episode=2,text=second,summary=second,causes=[1],set={key:value})]
    s=dict(title=rows[i].split('》')[0][2:],author='本轮模拟作者',episodes=eps,samples=samples,choices=choices)
    print(s['title'],sm.focus(sm.replay(s),[key,token.split('@')[0]]))
    p=root/f'stone{i}.md'
    if p.exists():
        scenes=p.read_text(encoding='utf8').strip().split('\n\n')
        counts=[len(re.findall('[一-鿿]',x)) for x in scenes]
        print('counts',i,counts)
        assert len(scenes)==3 and all(100<=n<=160 for n in counts)
