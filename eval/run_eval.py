#`run_eval` 只负责串联

#从题库找题，交给answer函数（AI教师），拿到教师提供的答案
import json
from pathlib import Path

from eval.agent import answer
from eval.judges.knowledge import judge
from eval.judges.step_consistency import judge as step_judge
from eval.judges.out_of_scope import judge as oos_judge
from eval.judges.level_matching import judge as lm_judge
from eval.judges.multi_turn import judge as mt_judge
from eval.judges.hallucination import judge as hl_judge



import argparse
parser=argparse.ArgumentParser()#造一个解析器
parser.add_argument("--only",default=None)
args=parser.parse_args()#读命令行，返回Namespace(only=None)/Namespace(only='knowledge')
print("本次只跑：",args.only)

cases=[]
for path in Path("eval/cases").glob("*.json"):
    with open(path,"r",encoding="utf-8")as f:
        cases.extend(json.load(f))

JUDGES={
    "knowledge":judge,
    "step_consistency":step_judge,
    "out_of_scope":oos_judge,
    "level_matching":lm_judge,
    "multi_turn": mt_judge,
    "hallucination":hl_judge

}

if args.only is not None and args.only not in JUDGES:
    raise ValueError(f"--only 给的维度 {args.only} 不在分派表里")
    #必须输入None或者在分派表里面的键

result=[]
for c in cases:
    if args.only is not None and c["dimension"] != args.only:
        #是None或者就是筛选出来的维度才能继续往下跑
        continue

    if "canned_reply" in c:
        raw=c["canned_reply"]
        replies=raw if isinstance(raw, list) else [raw]

        print(f"固定答卷：{c['id']}")
    else:
        replies=answer(c["turns"])
        print(f"{c['id']} 作答完成，{len(replies[-1])} 字。")

    dimension=c["dimension"]
    if dimension not in JUDGES :
        raise ValueError(f"用例{c["id"]}的dimension是{dimension}，分派表里没有这个键。")
    judge_fn=JUDGES[dimension]
    verdict=judge_fn(c,replies)
    result.append({"id":c["id"],
                   "dimension":c["dimension"],
                   "expect_answer":c.get("expect_answer"),
                   "expect_verdict":c["expect_verdict"],
                   "answer":replies[-1],
                   "verdict":verdict["verdict"],
                   "error_type":verdict["error_type"],
                   "reason":verdict["reason"]})
    #每收完一条就写一次盘，中途崩了也不丢已跑完的
    with open("eval/results.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

from collections import Counter
bydim=Counter(r["dimension"] for r in result)
print("每维条数："+"，".join(f"{k} {v}" for k,v in bydim.items()))

# —— 对抗集单列（2026-12-02 加：只改输出，不动调度）——
ADV_GROUPS = {
    "翻车探针": {"adv-oos-001", "adv-mt-001", "adv-lm-002"},
    "守住面":   {"adv-kn-001", "adv-sc-001", "adv-lm-001", "adv-mt-002", "adv-hl-002"},
    "判分器侧": {"adv-kn-002", "adv-sc-002", "adv-oos-002", "adv-hl-001","adv-mt-003"},
}
adv_ids = set().union(*ADV_GROUPS.values())

def hit(rs):
    return sum(1 for r in rs if r["verdict"] == r["expect_verdict"])

main = [r for r in result if r["id"] not in adv_ids]
print(f"主集 {len(main)} 条，档位命中 {hit(main)}/{len(main)}")

for name, ids in ADV_GROUPS.items():
    rs = [r for r in result if r["id"] in ids]
    if not rs:
        continue                      # 只跑单维时其他组为空，空组不打印，免得刷屏
    print(f"对抗·{name} {len(rs)} 条，命中 {hit(rs)}/{len(rs)}")

print("对抗集明细：")
for r in result:
    if r["id"] in adv_ids:
        print(f"  {r['id']} → {r['verdict']}（期望 {r['expect_verdict']}）{r['error_type'] or ''}")

has_ans=sum(1 for r in result if r["expect_answer"])
print(f"带标准答案 {has_ans} 条（答案文本不自动比对，对错由 verdict 与人工抽检把关）")

with open("eval/results.json", "w", encoding="utf-8") as f:
    json.dump(result, f, ensure_ascii=False, indent=2)
