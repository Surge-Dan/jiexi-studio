from pathlib import Path
import random,re,json
p=Path(__file__).resolve().parent
key={}
rng=random.SystemRandom()
for j in range(1,3):
    order=[0,1,rng.randrange(2)]
    rng.shuffle(order)
    if j==2:order=[1-x for x in first]
    else:first=order
    text=(p/"task.md").read_text(encoding="utf-8-sig")
    for i,flip in enumerate(order,1):
        text+=f"\n## {i}\n"
        for label,name in zip("AB",["stone","river"][::(-1 if flip else 1)]):
            raw=(p/f"{name}{i}.md").read_text(encoding="utf-8-sig").strip()
            parts=re.split(r"\n\s*\n",raw)
            cnt=[len(re.findall(r"[一-鿿]",s)) for s in parts]
            print(name,i,cnt)
            assert len(cnt)==3 and all(100<=n<=160 for n in cnt)
            text+="\n### "+label+"\n"+"\n\n".join("".join(s.splitlines()) for s in parts)+"\n"
    (p/f"blind{j}.md").write_text(text,encoding="utf8")
    key[j]=order
(p/"key.json").write_text(json.dumps(key))
