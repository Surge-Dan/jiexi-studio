"""Regression cases use unrelated settings and deliberately contradictory feedback."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import series_memory as sm
import story_choices as story


def scene(move="抢修", driver="木匠", pace="加压", agency="独立选择"):
    return dict(move=move, driver=driver, goal="保住工钱", turn="封桥", quote="放下锤子",
                reveal="角色先知", pace=pace, agency=agency)


def ep(i, beat):
    return dict(episode=i, text=beat["quote"], summary="桥断", beats=[beat],
                causes=[i-1] if i>1 else [])


class Narrative(unittest.TestCase):
    def setUp(self):
        self.s = dict(author="作家", samples=[], episodes=[ep(1,scene()), ep(2,scene())])
        self.rule = dict(source="首稿", status="accepted", axis="pace", before="追", after="歇",
                         why="给代价留时间", **{"from":["加压"], "to":["停顿"]})

    def test_story_window(self):
        context = sm.replay(self.s, cast=["木匠", "徒弟"])["story"]
        self.assertEqual(context["no_recent_choice"], ["徒弟"])
        self.assertTrue(context["notes"])
        self.assertFalse(sm.replay(self.s,2)["story"]["notes"])
        self.s["episodes"].append(dict(episode=3,text="空",summary="空",causes=[2]))
        self.assertFalse(sm.replay(self.s)["story"]["recent"])

    def test_feedback_scope(self):
        data = dict(title="桥",serial=self.s)
        def add(*rows):
            return sm.feedback(data,dict(title="桥",author="作家",decisions=list(rows)))["story"]["choices"]
        local = dict(self.rule,source="结尾",after_move="抢修")
        self.assertEqual(add(local,self.rule),[local])
        self.assertEqual(add(dict(source="结尾",status="withdraw")),[self.rule])
        self.assertEqual(add(dict(self.rule,status="pending")),[])
        self.assertEqual(add(dict(self.rule,who="徒弟")),[])
        self.assertTrue(sm.replay(data["serial"],cast=["徒弟"])["story"]["choices"])
        with self.assertRaises(ValueError):
            add(dict(self.rule,to=["未知"]))

    def test_learning(self):
        new = ep(2,dict(scene("等船","徒弟","停顿","旁观"),quote="抱紧锤子"))
        edits = sm.revise(self.s,new)["decision_candidates"]
        self.assertEqual({r["axis"] for r in edits},{"agency","pace"})
        self.assertTrue(all(r["status"]=="pending" for r in edits))
        self.assertFalse(sm.replay(self.s)["story"]["choices"])
        new["text"]="不相关"
        with self.assertRaises(ValueError):
            sm.revise(self.s,new)

    def test_alternatives(self):
        self.s["decisions"]=[self.rule]
        context = sm.replay(self.s)["story"]
        result = story.compare(context,{"甲":[scene()],"乙":[scene("谈判","徒弟","停顿")]})
        self.assertEqual(result["甲"]["longest_repeat"],3)
        self.assertEqual(result["乙"]["choices"],{"徒弟":1})
        self.assertEqual(result["乙"]["precedents"]["首稿"]["adopted"],1)
        self.assertEqual(result["甲"]["precedents"]["首稿"]["discarded"],1)

    def test_seam(self):
        self.s["decisions"] = [dict(self.rule, to=["加压", "停顿", "转向"])]
        context = sm.replay(self.s)["story"]
        a = [scene(pace="停顿"), scene(pace="转向")]
        result = story.compare(context, {"甲":a,"乙":a[1:]})
        self.assertEqual(result["甲"]["precedents"]["首稿"]["adopted"], 1)
        self.assertEqual(result["乙"]["precedents"]["首稿"]["adopted"], 0)

    def test_draft_recheck(self):
        draft = ep(3,scene())
        draft["text"] = "放下锤子。抬起锤子。修好锤子。"
        review = sm.revise(dict(self.s,episodes=self.s["episodes"]+[draft]),draft)["cut_review"]
        self.assertIn("锤子",review[0]["phrases"])
        self.assertEqual(review[1]["move"],"抢修")
