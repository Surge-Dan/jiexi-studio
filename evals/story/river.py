from pathlib import Path
import sys,re
sys.dont_write_bytecode=True
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root/'river'/'scripts'))
import series_memory as sm, story_choices as sc
rules=[]
for axis,before,after,why,old,new in [
 ('reveal','最后才公布退赛','先退报名费再误会拿奖金','观众先懂，误会要花代价','同时揭晓','观众先知'),
 ('agency','老裁缝鼓励她走','拆店招垫车轮，误了开张','配角今天也有非办不可的事','协助','独立选择'),
 ('pace','第三场查账','封店、分面、另一人推车叫卖','压力后留白，再由另一个人接手','加压 加压 加压','加压 停顿 转向')]:
 rules.append(dict(axis=axis,before=before,after=after,why=why,source='模拟定稿'+axis,status='accepted',to=new.split(),**{'from':old.split()}))
def beat(move,driver,goal,turn,pace='加压',reveal='同时揭晓',agency='独立选择'):
 return dict(move=move,driver=driver,goal=goal,turn=turn,pace=pace,reveal=reveal,agency=agency)
for i,(title,cast,driver,prior,move,goal,state,options) in enumerate([
 ('好一个乖乖女',['鹿鸣于','表姐'],'鹿鸣于','鹿都在找笔迹证据','查笔迹','夺回署名',{'展签':'表姐','地点':'画室'},[
 ('撤签','鹿鸣于','保留表姐捐赠人身份','表姐误作撤捐，拆下自己的应试画'),
 ('换框','表姐','补上义卖缺口','应试画装进义卖框'),
 ('交画','鹿鸣于','把自己的画交给表姐捐','表姐要决定敢不敢签捐赠人')]),
 ('家里家外',['蔡晓艳','女儿'],'大人','大人轮流说服她','劝换衣','穿新衣拍全家福',{'新衣':'女儿不肯换','地点':'家中'},[
 ('比衣领','女儿','挡住蔡衣领破洞','蔡以为嫌领子大，剪下领子'),
 ('试穿','蔡晓艳','赶去照相','孩子替她遮衣领'),
 ('缝领','女儿','赶拍照前替蔡遮破洞','自己穿无领衣接手改衣')]),
 ('逃出大英博物馆',['小玉壶','记者'],'小玉壶','一遍遍试录家书','试录','给远方亲友带话',{'磁带':'只剩十秒','地点':'旅店房内'},[
 ('倒带','记者','让出口播位置','小玉壶误以为要抹掉家书，抢先录坏口播'),
 ('誊稿','记者','赶今天截稿','小玉壶看见损失'),
 ('接话','小玉壶','保住记者稿子','用剩余时间录双方都可用的问答')])
],1):
 # 前两场仅有提要，无逐场揭晓数据。旧场标签仅用于模拟相同动作。
 episodes=[dict(episode=k,text=prior,summary=prior,causes=[1] if k==2 else [],set=state if k==2 else {},beats=[dict(beat(move,driver,goal,next(iter(state.values()))),quote=prior)]) for k in (1,2)]
 series=dict(title=title,author='试题模拟',episodes=episodes,samples=[],decisions=sc.record([],rules))
 ctx=sm.focus(sm.replay(series,cast=cast),cast+list(state))
 print(title,ctx['state'],ctx['story']['notes'],ctx['story']['no_recent_choice'])
 print([r['why'] for r in ctx['story']['choices']])
 print(sc.compare(ctx['story'],{'继续原行动':[beat(move,driver,goal,'再次受阻'),beat('请求',driver,goal,'对方答应'),beat('帮忙',cast[1],goal,'完成',agency='协助')],'换手':[beat(*r,pace=p,reveal='观众先知' if j==0 else '同时揭晓') for j,(r,p) in enumerate(zip(options,['加压','停顿','转向']))]}))
 path=root/f'river{i}.md'
 if path.exists():
  parts=path.read_text(encoding='utf-8-sig').strip().split('\n\n')
  counts=[len(re.findall('[一-鿿]',s)) for s in parts]
  print(path.name,counts)
  assert len(parts)==3 and all(100<=x<=160 for x in counts)
