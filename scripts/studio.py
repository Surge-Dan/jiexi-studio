"""Bind the locally supplied optimized script-writing-studio edition to Jiexi."""
import argparse
import hashlib
from pathlib import Path
import tempfile

ROOT = Path(__file__).resolve().parents[1] / "references" / "studio"
EDITION = "4cb226d8f8fc09728b586adfdca1ed947b8b20a51be57be65b116ffe48f7e5df"
# Each row is one decision. Never load all files matching a numeric prefix.
ROUTES = {
    "故事开发、人物关系与大纲": "01-script-creation",
    "单场、单集、续写与扩缩写": "01b-script-drafting",
    "影视稿、小说化稿与分集格式": "01b-modes-format",
    "类型与节奏": "01b-rhythm-matrix",
    "写作起点": "01b-startup-triggers",
    "长稿分批与交稿": "01b-workflow-output",
    "中途改大纲等写作例外": "01b-boundary-examples",
    "剧本会诊": "02-script-doctor",
    "按题材选评审视角": "02-panels-examples",
    "诊断证据、粒度和优先级": "02-rules-granularity-output",
    "会诊流程": "02-startup-workflow",
    "材料不全与诊断交接": "02-boundary-interface",
    "对白、潜台词与表演": "03-dialogue-expert",
    "分镜设计": "04-ai-video-storyboard",
    "镜头拆分与时长": "04-core-workflow",
    "台词、运镜与参考图标注": "04-field-methods",
    "镜头参数速查": "04-appendices",
    "分镜疑难与长稿拆批": "04-boundary-diagnostics",
    "追逐、转场与摄影机运动": "04b-camera-action-cheatsheet",
    "徒手格斗": "04b-free-combat",
    "武侠与兵器": "04b-wuxia-weapons",
    "异能": "04b-superpower-action",
    "群战": "04b-battlefield-action",
    "资产规划": "05-asset-library",
    "素材分类与归档": "05-core-assets",
    "风格、定妆与服装": "05-style-character",
    "场景空间与连续性": "05-scene-continuity",
    "群演与道具": "05-crowd-prop",
    "从镜头反推缺少的素材": "05-handoff-output",
    "Seedance提示词": "06-seedance2-adapter",
    "提示词格式选择": "06-core-format",
    "复杂导演调度": "06-advanced-director",
    "首尾帧、延长与素材衔接": "06-continuity-assets",
    "提示词排错": "06-diagnostics",
    "找音乐、配乐表、音乐生成与听审": "07-post-music-sound-design",
}


def build(source, installed=False):
    guide = "source-guide.md" if installed else "SKILL.md"
    names = ["source-guide.md"] + sorted("references/" + v + ".md" for v in ROUTES.values())
    files = {}
    digest = hashlib.sha256()
    for name in names:
        path = source / (guide if name == names[0] else name)
        data = path.read_bytes()
        original = "SKILL.md" if name == names[0] else path.name
        digest.update(original.encode() + hashlib.sha256(data).digest())
        files[name] = data
    if digest.hexdigest() != EDITION:
        raise ValueError("文件与已核对的优化版不符，请核对来源和版本。未写入。")
    lines = ["# 本地创作方法索引", "",
             "原包署名为Revo AI导演团队。[原入口](source-guide.md)供核对原有分工。",
             "只取当前问题对应的一行。长文先按小标题选段，行号含首尾。", ""]
    for task, stem in ROUTES.items():
        name = "references/" + stem + ".md"
        body = files[name].decode("utf-8-sig").splitlines()
        lines.append(f"- [{task}]({name})")
        if len(body) > 350:
            headings = [(i, s[3:]) for i, s in enumerate(body, 1) if s.startswith("## ")]
            if headings:
                toc = f"contents/{stem}.md"
                lines[-1] += f" [按行选读]({toc})"
                sections = [f"# [{task}](../{name})"]
                for (start, title), (end, _) in zip(headings, headings[1:] + [(len(body)+1, "")]):
                    sections.append(f"- {start}–{end-1} {title}")
                files[toc] = ("\n".join(sections) + "\n").encode()
    files["index.md"] = ("\n".join(lines) + "\n").encode()
    return files


def bind(source=None, root=ROOT):
    files = build(source if source is not None else root, installed=source is None)
    if root.exists():
        if any((root / name).read_bytes() != data for name, data in files.items()):
            raise ValueError("本地资料有改动，已保留原文件。")
        return
    if source is None:
        raise ValueError("尚未安装。")
    with tempfile.TemporaryDirectory(dir=root.parent) as temp:
        bundle = Path(temp) / "studio"
        (bundle / "references").mkdir(parents=True)
        (bundle / "contents").mkdir()
        for name, data in files.items():
            (bundle / name).write_bytes(data)
        bundle.rename(root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", nargs="?", type=Path, help="原Skill目录，省略时检查已安装内容")
    try:
        bind(parser.parse_args().source)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"已核对原入口和{len(ROUTES)}份创作文件，索引可用。")
