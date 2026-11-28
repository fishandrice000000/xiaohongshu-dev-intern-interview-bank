#!/usr/bin/env python3
"""Turn the model's cluster-level equivalence decisions into merge/*.jsonl.

Cluster member order comes from data/work/clusters.md (stable, sorted atom ids).
Only groups listed here are merged; everything else stays singleton.
"""
import json, re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "data/work"

# clusters whose members all share one question target
ALL = [4,8,15,21,23,29,30,35,38,39,42,48,49,50,51,53,57,59,66,69,72,76,82,86,87,94,97,99,101,102,103,104,105,107,108,110,112,113,115,116,119,120,121,123,124,125,127,128,131,138,139,142,143,144,145,146,147,150,152,154,158,159,160,161,166,167,169,170,171,172,177,180,181,182,183,184,186,188,189,190,191,192,193,194,197,198,200,201,202,204,208,209,210,211,215,217,218,220,221,222,223,224,225,226,227,230,231,232,235,236,237,238,240,243,244,246,247,248,250,251,252,254,256,258,261,263,264,266,267,268,269,270,271,272,273,275,278,281,283,285,286,287,290,291,292,293,294,296,299,302,303,304]

# splits: only listed subgroups merge
GROUPS = {
 1: [[0,1,5,7,10,14,15,16,18],[2,6,8,9,12],[11,19]],
 2: [[0,1,2,3,4,5,8,10,11,13,16,17],[7,9,12,14,15,18]],
 6: [[0,1,2,4,5,6,7,8,9,10,11]],
 10: [[0,1,2,4,5,6,7]],
 12: [[0,1,2,4,5,6,7]],
 14: [[0,1,2,3,4,5]],
 17: [[1,2,3,4,5]],
 20: [[1,2,3,4,5]],
 25: [[1,2,3,4,5]],
 26: [[0,1,2,3,5]],
 27: [[1,5],[2,3,4]],
 28: [[0,3,4]],
 31: [[0,1,2,3]],
 32: [[0,2,4]],
 33: [[0,1,3]],
 36: [[0,1,2,4]],
 37: [[0,1,3,4]],
 40: [[0,1,3]],
 45: [[0,1,2]],
 47: [[0,2,3]],
 55: [[1,2,3]],
 61: [[0,2],[1,3]],
 63: [[1,2]],
 73: [[0,1]],
 85: [[0,1]],
 93: [[0,1]],
}

# multi-cluster groups: [(cluster, [member indexes])...], standard question
EXTRA = [
 ([(3,[0,4,5,6,9,10,14]),(5,[0,1,10]),(19,[3])], "进程、线程、协程的区别是什么？"),
 ([(3,[1,2,3,7,8,11,12,13]),(5,[2,3,4,5,6,7,8,9,11,12]),(19,[0,1,4])], "进程和线程的区别是什么？"),
 ([(11,list(range(8))),(34,[0,4]),(78,list(range(3))),(305,list(range(2)))], "MySQL 的事务隔离级别有哪些？"),
 ([(34,[1,2,3])], "MySQL 默认的事务隔离级别是什么？"),
 ([(16,list(range(7))),(81,list(range(3))),(219,list(range(2))),(300,[1])], "MySQL 索引的底层结构是什么？"),
 ([(157,list(range(2))),(212,list(range(2)))], "什么是索引？"),
 ([(46,list(range(4))),(95,list(range(3))),(96,list(range(3))),(133,list(range(2)))], "实现 LRU 缓存。"),
 ([(100,list(range(2))),(109,list(range(2)))], "实现带 TTL 的 LRU 缓存。"),
 ([(52,list(range(4))),(62,list(range(3))),(92,list(range(3)))], "Redis 有哪些数据类型？"),
 ([(54,list(range(4))),(175,list(range(2))),(187,list(range(2))),(196,list(range(2))),(260,[0])], "如何保证 Redis 和 MySQL 的数据一致性？"),
 ([(64,list(range(3))),(229,list(range(2)))], "Redis 分布式锁怎么实现？"),
 ([(18,list(range(6))),(68,list(range(3))),(295,list(range(2)))], "线程池的核心参数有哪些？"),
 ([(91,list(range(3))),(117,list(range(2))),(265,list(range(2)))], "MySQL 为什么使用 B+ 树？"),
 ([(75,list(range(3))),(126,list(range(2)))], "用户态和内核态有什么区别？"),
 ([(58,list(range(4))),(74,list(range(3)))], "volatile 的作用是什么？"),
 ([(13,[0,1,3,4,5,6]),(67,list(range(3))),(277,list(range(2)))], "进程间通信的方式有哪些？"),
 ([(65,list(range(3))),(155,list(range(2)))], "如何评估 Agent 的效果？"),
 ([(90,list(range(3))),(203,list(range(2))),(262,list(range(2)))], "什么是 RAG？"),
 ([(216,list(range(2))),(255,list(range(2)))], "介绍一下 MCP。"),
 ([(199,[1]),(242,list(range(2)))], "MCP 和 Function Calling 有什么区别？"),
 ([(206,list(range(2))),(228,list(range(2))),(253,list(range(2)))], "MySQL 的存储引擎有哪些？"),
 ([(233,list(range(2))),(276,list(range(2))),(301,list(range(2)))], "索引失效的情况有哪些？"),
 ([(56,list(range(4))),(163,list(range(2)))], "Redis 的持久化机制有哪些？"),
 ([(168,list(range(2)))], "URL 从输入到渲染的整个流程是怎样的？"),
 ([(274,list(range(2)))], "输入 URL 访问网页的网络过程是怎样的？"),
 ([(245,list(range(2))),(279,list(range(2)))], "你用的 Embedding 模型是什么？"),
 ([(134,list(range(2)))], "为什么要自己搞一个 Code Agent？其中哪部分比较有挑战？"),
 ([(176,list(range(2)))], "为什么做这个 Coding Agent 项目？"),
 ([(156,list(range(2))),(259,list(range(2)))], "Pico 的恢复机制是怎么做的？"),
 ([(77,list(range(3))),(289,list(range(2)))], "乐观锁和悲观锁有什么区别？"),
 ([(89,list(range(3))),(297,list(range(2)))], "括号匹配。"),
 ([(165,list(range(2))),(249,list(range(2)))], "常见排序算法有哪些？"),
 ([(9,[0,1,2,3,4,5,7,8]),(83,list(range(3)))], "无重复字符的最长子串。"),
 ([(24,[0,2,3,4]),(195,list(range(2)))], "Redis ZSet 底层的数据结构是什么？"),
 ([(88,list(range(3)))], "HashMap 是线程安全的吗？"),
 ([(239,list(range(2)))], "HashMap 为什么不是线程安全的？"),
 ([(22,list(range(6))),(122,list(range(2)))], "MCP 和 Skill 有什么区别？"),
 ([(41,[1,2,3]),(80,[1,2])], "Agent 和 Workflow 有什么区别？"),
 ([(174,list(range(2))),(44,[0,3])], "为什么需要线程池？"),
 ([(179,list(range(2)))], "项目的记忆模块是如何设计的？"),
 ([(280,list(range(2)))], "讲一下 Code Agent 的 memory 设计。"),
 ([(15,list(range(7))),(20,[1,2,3,4,5])], "TCP 和 UDP 有什么区别？"),
 ([(26,[0,1,2,3,5]),(110,list(range(2)))], "MVCC 的实现原理是什么？"),
 ([(76,list(range(3))),(180,list(range(2)))], "JVM 的内存区域是如何划分的？"),
 ([(181,list(range(2))),(194,list(range(2)))], "如何解决大模型幻觉？"),
 ([(225,list(range(2))),(266,list(range(2)))], "Agent 的上下文管理应该如何设计？"),
 ([(7,[0,2,4,5,6,8]),(132,list(range(2))),(63,[1,2])], "RAG 的完整流程是什么？"),
 ([(151,list(range(2)))], "Redis 有哪些数据类型？分别适用于什么场景？"),
 ([(288,list(range(2)))], "Redis 的持久化方式有哪些？各自的优缺点是什么？"),
]

EXTRA_IDS = [
 (["R1b9b2b2c7a61:01","Ra52c718a71a9:01"], "讲讲实现过程中的难点和亮点。"),
 (["R205045559125:01","R0779d3c75005:01"], "Pico 中有哪些工具？工具调用怎么做的？怎么加新工具？"),
 (["R2e071094dbff:01","R77a4c1fd6181:01"], "讲一下线程池。"),
 (["R537526cd590a:01","R18a8b43235e7:01"], "最小覆盖子串。"),
 (["R21da0231524e:01","R4ee71f757a56:01"], "可重复读是怎么实现的？"),
 (["R6aabfa029b4a:01","R15650901d868:02"], "Embedding 模型是怎么选择的？"),
 (["R54ab3579fe34:01","Rff70252a9303:01"], "进程和线程之间的通信方式有哪些？"),
 (["Rf69862e7b1d4:01","R4a0c3b5f8982:01"], "线上频繁 Full GC 怎么排查？"),
]

Q = {}

def main():
    text = (WORK/"clusters.md").read_text(encoding="utf-8")
    clusters = {}
    cur = None
    for line in text.splitlines():
        m = re.match(r"^## C(\d+) ", line)
        if m:
            cur = int(m.group(1)); clusters[cur] = []
        elif cur and line.startswith("- R"):
            clusters[cur].append(line.split()[1])
    atoms = [json.loads(l) for l in open(WORK/"atomic_questions.jsonl")]
    by_id = {a["atom_id"]: a for a in atoms}
    extra_clusters = {c for spec, _ in EXTRA for c, _ in spec}
    for c in list(ALL):
        if c in extra_clusters:
            ALL.remove(c)
    for c in list(GROUPS):
        if c in extra_clusters:
            del GROUPS[c]
    used, groups = set(), []
    def add(ids, q=None, why=None):
        ids = list(dict.fromkeys(ids))
        for i in ids:
            if i in used: raise SystemExit(f"overlap {i}")
            used.add(i)
        groups.append({"m": ids, "q": q, "why": why or "复核候选簇：技术对象与提问目标一致，范围、版本和场景约束无差异，仅表述不同。"})
    for c in ALL:
        add(clusters[c])
    for c, gs in GROUPS.items():
        for g in gs:
            add([clusters[c][i] for i in g])
    for spec, q in EXTRA:
        ids = []
        for c, idxs in spec:
            ids += [clusters[c][i] for i in idxs]
        add(ids, q=q)
    for ids, q in EXTRA_IDS:
        add(ids, q=q)
    # choose question for groups without explicit q: most frequent phrasing, longest tiebreak
    for g in groups:
        if g["q"]: continue
        qs = [by_id[i]["question"] for i in g["m"]]
        cnt = Counter(qs)
        best = sorted(cnt.items(), key=lambda kv: (-kv[1], -len(kv[0])))[0][0]
        topic = by_id[g["m"][0]]["_topic_code"]
        best = (best.replace("（腾讯一面）","").replace("（字节一面）","")
                    .replace("（追问）","").replace("(追问)","").strip())
        best = best.rstrip("？?") if best.endswith("？?") else best
        if topic.startswith("algo."):
            best = best.rstrip("。")
        elif best[-1:] in "。？！?！":
            pass
        elif best.startswith(("说","讲","介绍","聊","谈","解释","描述","说明","简述")):
            best = best.rstrip("。") + "。"
        else:
            best = best.rstrip("。") + "？"
        g["q"] = best
        g["t"] = topic
    append = {"R653f97d5fe3f:02": "如何解决大模型幻觉？",
              "R00369883c057:02": "RAG 的完整流程是什么？",
              "R69ee974ff06b:01": "类的加载过程"}
    for aid, qkey in append.items():
        if aid in used: raise SystemExit(f"append atom already used {aid}")
        target = next((g for g in groups if qkey in g["q"]), None)
        if target is None: raise SystemExit(f"append target missing {qkey}")
        target["m"].append(aid); used.add(aid)
    for g in groups:
        if "t" not in g: g["t"] = by_id[g["m"][0]]["_topic_code"]
    for g in groups:
        if len(g["m"]) < 2: continue
        q = g["q"]
        if g["t"].startswith("algo."):
            why = f"成员均为同一道编程题「{q}」，题面、输入输出与实现要求一致，未合入区间反转、TTL、并发等变体。"
        else:
            why = f"成员均询问「{q}」，技术对象、提问目标与答案范围一致，未增加版本、场景或实现约束，差异仅为表述。"
        if any(by_id[i].get("context") for i in g["m"]):
            why += "各来源的项目背景只用于说明语境，不改变该题的技术目标。"
        g["why"] = why
    # merge groups with identical q and topic (cross-cluster leftovers)
    merged = {}
    for g in groups:
        key = (g["q"], g["t"])
        if key in merged:
            merged[key]["m"] += g["m"]
        else:
            merged[key] = g
    out = list(merged.values())
    OUT = WORK/"merge"; OUT.mkdir(exist_ok=True)
    with open(OUT/"all.jsonl","w",encoding="utf-8") as f:
        for g in out:
            f.write(json.dumps(g, ensure_ascii=False)+"\n")
    print(json.dumps({"groups":len(out),"atoms_in_groups":sum(len(g['m']) for g in out)}))
    QFIX = {
      "你了解 ThreadLocal 吗？": "介绍一下 ThreadLocal。",
      "Agent 之间如何状态通信？": "多 Agent 之间如何通信？",
      "二叉树的最大宽度": "二叉树的宽度",
      "详细问了下怎么做的评测，怎么设计的 benchmark。": "怎么设计评测 benchmark？",
      "了解 Kafka 吗？怎么保证消息不丢失？": "Kafka 怎么保证消息不丢失？",
      "能介绍一下 SSE 是什么吗？": "SSE 是什么？",
      "GET / POST 有什么区别？": "GET 和 POST 有什么区别？",
      "Redis 的过期淘汰策略有哪些？": "Redis 的淘汰策略有哪些？",
      "Redis 缓存过期策略有哪些？": "Redis 的过期策略有哪些？",
      "你用了布隆过滤器，它的底层原理是什么？": "布隆过滤器的底层原理是什么？",
      "synchronized 锁的实现原理是什么？": "synchronized 的实现原理是什么？",
      "TCP 和 UDP 的区别是什么？": "TCP 和 UDP 有什么区别？",
      "JVM 的内存区域是怎么划分的？": "JVM 的内存区域是如何划分的？",
      "怎么抑制幻觉的？": "如何解决大模型幻觉？",
      "HashMap 和 Hashtable 的底层实现有什么区别？": "HashMap 和 Hashtable 有什么区别？",
      "垃圾回收器讲一下？": "讲一下垃圾回收器。",
    }
    for g in out:
        g["q"] = QFIX.get(g["q"], g["q"])
    with open(OUT/"all.jsonl","w",encoding="utf-8") as f:
        for g in out:
            f.write(json.dumps(g, ensure_ascii=False)+"\n")
    for g in out:
        if len(g["m"])>1: print(len(g["m"]), g["t"], g["q"])

if __name__ == "__main__": main()
