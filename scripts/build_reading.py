#!/usr/bin/env python3
"""Build the clean, knowledge-oriented reading edition.

The script reads the finished standard-question bank and provenance mapping,
filters by the *original* primary topic, and writes only to output/reading/.

No standard question text, id, topic path, provenance, or semantic-merge result
is modified.  The reading edition is a deterministic projection of those data.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from reading_clusters import CLUSTER_HEADING_FILES, CLUSTER_ORDER_BY_FILE, cluster_key
from reading_common import (
    EXCLUDED_PRIMARIES,
    FREQ_THRESHOLD,
    READING_DIR,
    ROOT,
    compute_frequency,
    input_hashes,
    load_data,
    normalize_space,
    split_kept,
)


# ---------------------------------------------------------------------------
# Learning order and file layout
# ---------------------------------------------------------------------------

PRIMARY_ORDER = [
    "计算机基础",
    "编程题",
    "计算机网络",
    "操作系统",
    "Java",
    "Spring",
    "数据库",
    "缓存",
    "消息队列",
    "系统设计",
    "工程实践",
    "RAG",
    "Agent",
    "项目",
]

TOPIC_ORDER: dict[str, dict[str, list[str]]] = {
    "Agent": {
        "基础": ["概念与组成"],
        "执行机制": ["执行模式", "ReAct", "Plan-and-Execute", "模式比较"],
        "工程": ["架构与设计", "沙箱与执行环境", "性能与成本"],
        "上下文": ["上下文管理"],
        "记忆": ["记忆系统"],
        "工具": ["工具调用", "Skill", "MCP"],
        "规划": ["任务规划"],
        "意图": ["意图识别"],
        "多智能体": ["协作"],
        "应用": ["代码 Agent"],
        "安全": ["幻觉与防护"],
        "评估": ["Agent/LLM 应用评估"],
        "框架": ["LangChain/LangGraph"],
        "Prompt": ["Prompt 工程", "Prompt Cache"],
        "数据": ["数据构造"],
        "模型": ["微调"],
    },
    "Java": {
        "语言基础": [
            "语法与特性",
            "版本特性",
            "异常",
            "String",
            "泛型",
            "面向对象",
            "反射",
            "Stream",
            "IO/NIO",
        ],
        "集合": ["HashMap", "ConcurrentHashMap", "其他容器", "List", "Set"],
        "并发": [
            "线程基础",
            "线程池",
            "锁与 AQS",
            "JMM 与 volatile",
            "CAS 与原子类",
            "并发工具类",
            "Future/CompletableFuture",
            "并发问题与排查",
        ],
        "JVM": ["内存结构", "垃圾回收", "类加载", "调优与排查"],
        "持久层": ["MyBatis"],
    },
    "数据库": {
        "MySQL": [
            "基础",
            "索引",
            "事务",
            "MVCC",
            "锁",
            "SQL 与优化",
            "表结构设计",
            "存储与日志",
            "分库分表",
            "主从与复制",
        ],
        "NoSQL": ["其他数据库"],
    },
    "缓存": {
        "Redis": [
            "基础",
            "数据结构",
            "缓存问题",
            "一致性与补偿",
            "过期与淘汰",
            "持久化",
            "分布式锁",
            "Lua 脚本与原子性",
            "高可用与集群",
            "性能与运维",
        ]
    },
    "RAG": {
        "基础": ["原理与流程", "完整流程"],
        "索引": ["切分 Chunk", "Embedding"],
        "检索": [
            "召回策略",
            "查询改写与扩展",
            "向量索引与 ANN",
            "多路融合 RRF/MMR",
            "重排",
        ],
        "优化": ["效果优化"],
        "评估": ["RAG 效果评估", "效果不佳排查"],
        "工程": ["系统实现"],
        "变体": ["多模态/多路 RAG", "GraphRAG/知识图谱"],
    },
    "系统设计": {
        "架构": ["高并发与场景设计"],
        "分布式": [
            "理论与一致性",
            "限流与熔断",
            "分布式锁",
            "唯一 ID",
            "RPC 与注册中心",
        ],
        "微服务": ["服务治理"],
        "负载均衡": ["策略与场景"],
        "网关": ["网关与反向代理"],
    },
    "编程题": {
        "数组": ["数组与矩阵"],
        "字符串": ["字符串处理"],
        "链表": ["链表操作"],
        "栈与队列": ["栈/队列"],
        "哈希": ["哈希与相似判定"],
        "堆": ["堆与 TopK"],
        "树": ["二叉树与遍历"],
        "图": ["图与搜索"],
        "排序": ["排序与查找"],
        "二分": ["二分查找"],
        "动态规划": ["DP"],
        "回溯": ["回溯与 DFS"],
        "贪心": ["贪心与模拟"],
        "数学": ["位运算与数学"],
        "设计题": ["数据结构设计"],
        "并发": ["并发编程实现"],
        "场景题": ["海量数据与系统场景"],
        "智力题": ["智力与推算"],
        "其他": ["未细分题"],
    },
    "计算机网络": {
        "基础": ["分层模型"],
        "传输层": ["TCP/UDP"],
        "应用层": ["HTTP", "HTTPS/TLS", "DNS", "其他协议"],
        "Web 安全": ["常见攻击"],
    },
    "操作系统": {
        "进程": ["进程与调度"],
        "线程": ["线程与同步"],
        "内存": ["虚拟内存"],
        "IO": ["IO 模型"],
        "Linux": ["常用命令与原理"],
        "内核": ["内核态与用户态"],
    },
    "消息队列": {
        "基础": ["原理"],
        "可靠性": ["不丢不重与顺序"],
        "Kafka": ["原理与使用"],
        "RabbitMQ": ["原理与使用"],
        "RocketMQ": ["原理与使用"],
    },
    "工程实践": {
        "构建": ["Maven/Gradle"],
        "工具": ["Git"],
        "质量": ["测试"],
        "部署": ["Docker", "Kubernetes"],
        "前端": ["框架与部署"],
    },
    "计算机基础": {
        "数据结构": ["基础结构"],
        "程序设计": ["面向对象与设计模式"],
        "编译原理": ["基础"],
    },
    "Spring": {
        "核心": ["IoC", "AOP", "循环依赖", "扩展点"],
        "数据": ["事务"],
        "Web": ["Spring MVC"],
        "安全": ["认证授权"],
        "框架": ["Spring Boot", "Spring Cloud"],
    },
}

FILE_OVERRIDES: dict[tuple[str, str, tuple[str, ...]], str] = {
    ("Agent", "基础", ("概念与组成",)): "基础-概念与组成.md",
    ("Agent", "评估", ("Agent/LLM 应用评估",)): "应用评估.md",
    ("Agent", "应用", ("代码 Agent",)): "应用-代码Agent.md",
    ("Agent", "框架", ("LangChain/LangGraph",)): "框架-LangChain-LangGraph.md",
    ("Agent", "Prompt", ("Prompt 工程", "Prompt Cache")): "Prompt-工程与缓存.md",
    ("Agent", "数据", ("数据构造",)): "数据构造.md",
    ("Java", "语言基础", ("语法与特性", "版本特性", "异常", "String", "泛型", "面向对象", "反射", "Stream", "IO/NIO")): "语言基础.md",
    ("Java", "持久层", ("MyBatis",)): "持久层-MyBatis.md",
    ("Java", "并发", ("锁与 AQS",)): "并发-锁与AQS.md",
    ("Java", "并发", ("JMM 与 volatile",)): "并发-JMM与volatile.md",
    ("Java", "并发", ("CAS 与原子类",)): "并发-CAS与原子类.md",
    ("数据库", "NoSQL", ("其他数据库",)): "NoSQL-其他数据库.md",
    ("数据库", "MySQL", ("SQL 与优化",)): "MySQL-SQL与优化.md",
    ("缓存", "Redis", ("Lua 脚本与原子性",)): "Redis-Lua脚本与原子性.md",
    ("RAG", "基础", ("原理与流程", "完整流程")): "基础-原理与完整流程.md",
    ("RAG", "索引", ("切分 Chunk", "Embedding")): "索引-切分与Embedding.md",
    ("RAG", "评估", ("RAG 效果评估", "效果不佳排查")): "评估-效果与排查.md",
    ("RAG", "工程", ("系统实现",)): "工程-系统实现.md",
    ("RAG", "变体", ("多模态/多路 RAG", "GraphRAG/知识图谱")): "变体-多模态与GraphRAG.md",
    ("RAG", "优化", ("效果优化",)): "优化-效果优化.md",
    ("RAG", "检索", ("向量索引与 ANN",)): "检索-向量索引与ANN.md",
    ("RAG", "检索", ("多路融合 RRF/MMR",)): "检索-多路融合RRF与MMR.md",
    ("系统设计", "分布式", ("唯一 ID",)): "分布式-唯一ID.md",
    ("系统设计", "分布式", ("分布式锁",)): "分布式锁.md",
    ("系统设计", "分布式", ("RPC 与注册中心",)): "分布式-RPC与注册中心.md",
    ("编程题", "数组", ("数组与矩阵",)): "数组与矩阵.md",
    ("编程题", "字符串", ("字符串处理",)): "字符串处理.md",
    ("编程题", "链表", ("链表操作",)): "链表操作.md",
    ("编程题", "栈与队列", ("栈/队列",)): "栈与队列.md",
    ("编程题", "哈希", ("哈希与相似判定",)): "哈希与相似判定.md",
    ("编程题", "堆", ("堆与 TopK",)): "堆与TopK.md",
    ("编程题", "树", ("二叉树与遍历",)): "二叉树与遍历.md",
    ("编程题", "图", ("图与搜索",)): "图与搜索.md",
    ("编程题", "排序", ("排序与查找",)): "排序与查找.md",
    ("编程题", "二分", ("二分查找",)): "二分查找.md",
    ("编程题", "动态规划", ("DP",)): "动态规划.md",
    ("编程题", "回溯", ("回溯与 DFS",)): "回溯与DFS.md",
    ("编程题", "贪心", ("贪心与模拟",)): "贪心与模拟.md",
    ("编程题", "数学", ("位运算与数学",)): "位运算与数学.md",
    ("编程题", "设计题", ("数据结构设计",)): "数据结构设计.md",
    ("编程题", "并发", ("并发编程实现",)): "并发编程实现.md",
    ("编程题", "场景题", ("海量数据与系统场景",)): "海量数据与系统场景.md",
    ("编程题", "智力题", ("智力与推算",)): "智力与推算.md",
    ("编程题", "其他", ("未细分题",)): "其他编程题.md",
    ("计算机网络", "基础", ("分层模型",)): "基础-分层模型.md",
    ("计算机网络", "传输层", ("TCP/UDP",)): "传输层-TCP-UDP.md",
    ("计算机网络", "Web 安全", ("常见攻击",)): "Web安全-常见攻击.md",
    ("操作系统", "进程", ("进程与调度",)): "进程-进程与调度.md",
    ("操作系统", "线程", ("线程与同步",)): "线程-线程与同步.md",
    ("操作系统", "内存", ("虚拟内存",)): "内存-虚拟内存.md",
    ("操作系统", "IO", ("IO 模型",)): "IO-IO模型.md",
    ("操作系统", "Linux", ("常用命令与原理",)): "Linux-常用命令与原理.md",
    ("操作系统", "内核", ("内核态与用户态",)): "内核-内核态与用户态.md",
    ("消息队列", "基础", ("原理",)): "基础-原理.md",
    ("消息队列", "可靠性", ("不丢不重与顺序",)): "可靠性-不丢不重与顺序.md",
    ("消息队列", "Kafka", ("原理与使用",)): "Kafka-原理与使用.md",
    ("消息队列", "RabbitMQ", ("原理与使用",)): "RabbitMQ-原理与使用.md",
    ("消息队列", "RocketMQ", ("原理与使用",)): "RocketMQ-原理与使用.md",
    ("工程实践", "构建", ("Maven/Gradle",)): "构建-Maven与Gradle.md",
    ("工程实践", "工具", ("Git",)): "工具-Git.md",
    ("工程实践", "质量", ("测试",)): "质量-测试.md",
    ("工程实践", "部署", ("Docker", "Kubernetes")): "部署-Docker与Kubernetes.md",
    ("工程实践", "前端", ("框架与部署",)): "前端-框架与部署.md",
    ("计算机基础", "数据结构", ("基础结构",)): "数据结构-基础结构.md",
    ("计算机基础", "程序设计", ("面向对象与设计模式",)): "程序设计-面向对象与设计模式.md",
    ("计算机基础", "编译原理", ("基础",)): "编译原理-基础.md",
    ("Spring", "核心", ("IoC", "AOP", "循环依赖", "扩展点")): "核心机制.md",
    ("Spring", "数据", ("事务",)): "数据-事务.md",
    ("Spring", "Web", ("Spring MVC",)): "Web-Spring-MVC.md",
    ("Spring", "安全", ("认证授权",)): "安全-认证授权.md",
    ("Spring", "框架", ("Spring Boot", "Spring Cloud")): "框架-SpringBoot与SpringCloud.md",
}

TITLE_OVERRIDES: dict[tuple[str, str, tuple[str, ...]], str] = {
    ("Agent", "Prompt", ("Prompt 工程", "Prompt Cache")): "Prompt：工程与缓存",
    ("Agent", "评估", ("Agent/LLM 应用评估",)): "应用评估",
    ("Agent", "数据", ("数据构造",)): "数据构造",
    ("Agent", "应用", ("代码 Agent",)): "应用：代码 Agent",
    ("Agent", "框架", ("LangChain/LangGraph",)): "框架：LangChain / LangGraph",
    ("Java", "语言基础", ("语法与特性", "版本特性", "异常", "String", "泛型", "面向对象", "反射", "Stream", "IO/NIO")): "语言基础",
    ("Java", "持久层", ("MyBatis",)): "持久层：MyBatis",
    ("数据库", "NoSQL", ("其他数据库",)): "NoSQL：其他数据库",
    ("RAG", "基础", ("原理与流程", "完整流程")): "基础：原理与完整流程",
    ("RAG", "索引", ("切分 Chunk", "Embedding")): "索引：切分与 Embedding",
    ("RAG", "评估", ("RAG 效果评估", "效果不佳排查")): "评估：效果与排查",
    ("RAG", "变体", ("多模态/多路 RAG", "GraphRAG/知识图谱")): "变体：多模态与 GraphRAG",
    ("Spring", "核心", ("IoC", "AOP", "循环依赖", "扩展点")): "核心：IoC / AOP / 循环依赖 / 扩展点",
    ("Spring", "框架", ("Spring Boot", "Spring Cloud")): "框架：Spring Boot / Spring Cloud",
    ("工程实践", "部署", ("Docker", "Kubernetes")): "部署：Docker / Kubernetes",
}

STAGE_TITLES = [
    "基础与概念",
    "原理与机制",
    "设计与实现",
    "对比与选型",
    "场景与优化",
    "深入追问",
]

# Rule order matters; stage indices are the *reading* order below.
STAGE_RULES: list[tuple[int, re.Pattern[str]]] = [
    (
        3,
        re.compile(
            r"区别|差异|对比|比较|优缺点|优劣|选型|为什么用|为什么选择|为什么使用|为什么采用|为什么不|"
            r"替代|相比|\bvs\b|哪个更好|哪个好|有什么不同|有何不同|不同点|相同点|还是.*好"
        ),
    ),
    (
        4,
        re.compile(
            r"场景|线上|优化|性能|压测|高并发|排查|定位|故障|异常|超时|失败|死循环|踩过.*坑|坑|"
            r"监控|指标|降本|成本|限流|熔断|降级|兜底|一致性|幂等|重复|丢失|积压|雪崩|穿透|"
            r"击穿|污染|冲突|失效|过期|淘汰|调优|吞吐|延迟|耗时|内存占用|OOM|溢出|安全防护|"
            r"拦截|隔离|恢复|重试|补偿|对账|回滚|死锁|饥饿|惊群|大key|热key"
        ),
    ),
    (
        1,
        re.compile(
            r"运行原理|底层原理|底层结构|实现原理|工作原理|执行流程|完整流程|整体流程|"
            r"生命周期|状态流转|数据结构|存储结构|内部结构|原理|机制|底层|如何工作|怎么工作"
        ),
    ),
    (
        0,
        re.compile(
            r"是什么|什么是|概念|理解|介绍一下|介绍|了解|定义|含义|分类|种类|有哪些|包含|包括|"
            r"组成|模块|为什么需要|为什么要有|价值|意义|核心|基础|概述|整体|参数|类型|方式|方法|"
            r"解决什么问题|解决什么|用来做什么|做什么|干什么|有什么作用|有什么用|有什么优势|"
            r"优势和|局限性|缺点|优点|难点|挑战|有什么问题|存在哪些问题"
        ),
    ),
    (
        2,
        re.compile(
            r"设计|实现|怎么做|如何做|怎么处理|如何处理|如何解决|怎么解决|方案|搭建|开发|配置|"
            r"支持|接入|封装|改造|拆分|扩展|避免|防止|限制|控制|管理|保证|如何|怎么"
        ),
    ),
    (
        1,
        re.compile(
            r"为什么|原因|触发|执行|运行|作用|影响|如何判断|怎么判断|判断|过程|状态|调度|"
            r"存储|读取|写入|加载|同步|通信|协议|算法"
        ),
    ),
]

AGENT_PLATFORM_TYPE = "Agent 平台与多智能体"
AGENT_APP_TYPE = "Agent 应用与大模型项目"
OTHER_PROJECT_TYPE = "其他与背景未注明项目"
GENERAL_PROJECT_TYPE = "通用项目与研发流程"

PROJECT_TYPE_ORDER = [
    "Coding Agent 与代码智能体",
    AGENT_PLATFORM_TYPE,
    AGENT_APP_TYPE,
    "RAG 与知识库",
    "电商、营销与支付",
    "IM、客服与社交",
    "高并发、分布式与基础架构",
    "业务平台与全栈系统",
    "算法、数据与科研",
    OTHER_PROJECT_TYPE,
    GENERAL_PROJECT_TYPE,
]

PROJECT_TYPE_FILES = {
    "Coding Agent 与代码智能体": "Coding-Agent与代码智能体.md",
    AGENT_PLATFORM_TYPE: "Agent平台与多智能体.md",
    AGENT_APP_TYPE: "Agent应用与大模型项目.md",
    "RAG 与知识库": "RAG与知识库.md",
    "电商、营销与支付": "电商营销与支付.md",
    "IM、客服与社交": "IM客服与社交.md",
    "高并发、分布式与基础架构": "高并发分布式与基础架构.md",
    "业务平台与全栈系统": "业务平台与全栈系统.md",
    "算法、数据与科研": "算法数据与科研.md",
    OTHER_PROJECT_TYPE: "其他与背景未注明项目.md",
    GENERAL_PROJECT_TYPE: "通用项目与研发流程.md",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def sanitize_filename(name: str) -> str:
    name = name.replace("/", "-").replace("\\", "-").replace(" ", "-")
    name = name.replace("：", "-").replace("（", "-").replace("）", "")
    name = re.sub(r"-+", "-", name).strip("-")
    return name


def file_name_for(primary: str, secondary: str, tertiaries: list[str]) -> str:
    key = (primary, secondary, tuple(tertiaries))
    if key in FILE_OVERRIDES:
        return FILE_OVERRIDES[key]
    if len(tertiaries) == 1:
        if secondary == tertiaries[0]:
            return sanitize_filename(secondary) + ".md"
        return sanitize_filename(secondary) + "-" + sanitize_filename(tertiaries[0]) + ".md"
    return sanitize_filename(secondary) + ".md"


def title_for(primary: str, secondary: str, tertiaries: list[str]) -> str:
    key = (primary, secondary, tuple(tertiaries))
    if key in TITLE_OVERRIDES:
        return TITLE_OVERRIDES[key]
    if primary == "编程题" and len(tertiaries) == 1:
        return tertiaries[0]
    if len(tertiaries) == 1:
        if secondary == tertiaries[0]:
            return tertiary_title(tertiaries[0])
        return f"{secondary}：{tertiaries[0]}"
    return secondary


def tertiary_title(tertiary: str) -> str:
    return tertiary.replace("/", " / ")


def stage_index(text: str) -> int:
    for index, pattern in STAGE_RULES:
        if pattern.search(text):
            return index
    return 5


def anchor_id(question_id: str) -> str:
    return "q" + question_id[1:].lower()


def anchor_html(question_id: str) -> str:
    return f'<a id="{anchor_id(question_id)}"></a>'


def escape_link_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")


def chinese_number(value: int) -> str:
    digits = "零一二三四五六七八九"
    if value <= 0:
        return str(value)
    if value < 10:
        return digits[value]
    if value < 20:
        return "十" + (digits[value % 10] if value % 10 else "")
    if value < 100:
        return digits[value // 10] + "十" + (digits[value % 10] if value % 10 else "")
    return str(value)


def display_project_name(name: str | None) -> str:
    name = normalize_space(name)
    if not name:
        return ""
    name = re.sub(r"^项目[一二三四五六七八九十0-9]+[：:\-]?\s*", "", name)
    name = re.sub(r"^第[一二三四五六七八九十0-9]+个项目[：:\-]?\s*", "", name)
    name = name.strip(" ：:-")
    if len(name) >= 2 and name[0] in "（(" and name[-1] in "）)":
        name = name[1:-1].strip()
    if not name:
        return ""
    if re.fullmatch(r"[（(]?原文未给出.*[）)]?", name):
        return ""
    if name in {"项目", "简历项目", "实习项目", "未命名", "未给出项目名"}:
        return ""
    return name


def classify_project_text(text: str) -> str | None:
    t = text.lower()
    rules: list[tuple[str, str]] = [
        (
            "Coding Agent 与代码智能体",
            r"coding\s*agent|code\s*agent|coding|claude code|openhands|pico|编程助手|代码智能体|"
            r"代码 agent|ai coding|r-code|终端编程|代码助手|代码生成|cli agent|codeagent",
        ),
        (
            "算法、数据与科研",
            r"多模态|视觉检测|lstm|moe|器件|ros|点云|科研|后训练|微调|强化学习|agentic rl|"
            r"推理路径|翻译|邮件识别|证件解析|视频生成|深度学习|图像处理|算法研究|模型研究|评测项目",
        ),
        (
            "Agent 平台、多智能体与大模型应用",
            r"agent|智能体|multi-agent|多智能体|gui-agent|数字人|意图|自动化测试|智能运维|信审|"
            r"漏洞|编排|ai 产品|ai 项目|大模型|llm|ai 模拟面试|聊天机器人|echomind|ai 服务|"
            r"ai 助手|导购|医疗助手|工作流",
        ),
        (
            "RAG 与知识库",
            r"rag|知识库|知识图谱|文档问答|文档管理|检索|向量|智能网盘|问答系统|问答平台|知识",
        ),
        ("IM、客服与社交", r"客服|聊天|点赞|即时通信|消息会话|\bim\b|通讯"),
        (
            "电商、营销与支付",
            r"秒杀|会员|优惠券|电商|支付|订单|返点|结算|点评|生活服务|本地生活|抢券|云享屏|"
            r"营销|商品|交易|铁路|购票|订餐|外卖|商城|库存",
        ),
        (
            "高并发、分布式与基础架构",
            r"webserver|rpc|分布式|高并发|数据同步|调度|cmdb|插件|广告|推送|网关|微服务|"
            r"任务轮询|黑白名单|数据平台|链路|基础架构|中间件|并发|缓存|事务|后台|后端|"
            r"服务端|压测|调用链|日志|无锁队列|消息队列",
        ),
        (
            "业务平台与全栈系统",
            r"全栈|业务|平台|系统|功能|流程|审批|管理|网盘|医疗|订餐|外卖|安卓|用药|巡航|"
            r"课程实验|开源",
        ),
    ]
    for name, pattern in rules:
        if re.search(pattern, t):
            return name
    return None


def agent_project_subtype(name: str, context: str) -> str:
    text = f"{name} {context}".lower()
    if re.search(
        r"平台|系统|multi-agent|多智能体|多 agent|planner|executor|critic|workflow|编排|"
        r"意图|自动化测试|运维|信审|漏洞|数字人|记忆|工具|rag|知识库|问答|工作流|研发|harness",
        text,
    ):
        return AGENT_PLATFORM_TYPE
    return AGENT_APP_TYPE


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------


@dataclass
class Question:
    qid: str
    text: str
    primary: str
    secondary: str
    tertiary: str
    context: str
    frequency: int
    atom_count: int
    project_id: str | None
    project_ids: list[str] = field(default_factory=list)
    project_type: str | None = None
    project_key: str | None = None
    stage: int = 0
    heading_title: str = ""
    body_order: int = 0
    render_parent: str | None = None
    direct_parent: str | None = None
    cluster: str | None = None


@dataclass
class ProjectInfo:
    project_id: str | None
    name: str
    context: str
    display_name: str
    project_type: str


@dataclass
class Heading:
    key: str
    title: str
    roots: list[Question] = field(default_factory=list)
    children: dict[str, list[Question]] = field(default_factory=dict)
    background: str | None = None


@dataclass
class FileSpec:
    path: str
    title: str
    link_title: str
    primary: str
    secondary: str
    tertiaries: list[str]
    kind: str
    project_type: str | None = None
    questions: list[Question] = field(default_factory=list)
    headings: list[Heading] = field(default_factory=list)
    high_questions: list[Question] = field(default_factory=list)
    project_infos: list[ProjectInfo] = field(default_factory=list)
    project_count: int = 0

    @property
    def question_count(self) -> int:
        return len(self.questions)

    @property
    def high_count(self) -> int:
        return len(self.high_questions)


# ---------------------------------------------------------------------------
# Loading and projection
# ---------------------------------------------------------------------------


def build_questions(data: dict) -> tuple[list[Question], list[dict], dict[str, list[dict]]]:
    bank_questions = data["questions"]
    kept_bank, excluded_bank = split_kept(bank_questions)
    frequencies = compute_frequency(kept_bank, data["mapping_by_atom"])

    kept: list[Question] = []
    for raw in kept_bank:
        qid = raw["question_id"]
        meta = frequencies[qid]
        path = raw["topic_path"]
        if path[0] == "项目" and len(meta["project_ids"]) > 1:
            raise ValueError(
                f"project question {qid} spans multiple project ids: {meta['project_ids']}"
            )
        kept.append(
            Question(
                qid=qid,
                text=raw["question"],
                primary=path[0],
                secondary=path[1],
                tertiary=path[2],
                context=normalize_space(raw.get("context")),
                frequency=meta["frequency"],
                atom_count=meta["atom_count"],
                project_id=meta["project_id"] if path[0] == "项目" else None,
                project_ids=list(meta["project_ids"]),
                stage=stage_index(raw["question"]),
            )
        )

    # Project metadata: the prepared project table is the authoritative source
    # for names/backgrounds.  Fall back to a question's own context only when
    # the project table has no context.
    context_fallback: dict[str | None, Counter[str]] = defaultdict(Counter)
    for question in kept:
        if question.primary == "项目" and question.context:
            context_fallback[question.project_id][question.context] += 1

    project_infos: dict[str | None, ProjectInfo] = {}
    all_project_ids = {q.project_id for q in kept if q.primary == "项目"}
    for project_id in all_project_ids:
        raw_project = data["projects"].get(project_id) if project_id else None
        name = normalize_space(raw_project.get("name") if raw_project else "")
        context = normalize_space(raw_project.get("context") if raw_project else "")
        if not context and context_fallback.get(project_id):
            context = context_fallback[project_id].most_common(1)[0][0]
        if project_id is None:
            project_type = GENERAL_PROJECT_TYPE
        else:
            project_type = classify_project_text(name) or classify_project_text(context)
            if not project_type:
                project_type = OTHER_PROJECT_TYPE
            if project_type == "Agent 平台、多智能体与大模型应用":
                project_type = agent_project_subtype(name, context)
        project_infos[project_id] = ProjectInfo(
            project_id=project_id,
            name=name,
            context=context,
            display_name=display_project_name(name),
            project_type=project_type,
        )

    for question in kept:
        if question.primary == "项目":
            info = project_infos[question.project_id]
            question.project_type = info.project_type
            question.project_key = question.project_id or "__none__"
            question.stage = stage_index(question.text)

    return kept, excluded_bank, project_infos


def build_normal_specs(kept: list[Question]) -> tuple[list[FileSpec], dict[tuple[str, str, str], FileSpec]]:
    by_primary: dict[str, list[Question]] = defaultdict(list)
    for question in kept:
        if question.primary != "项目":
            by_primary[question.primary].append(question)

    specs: list[FileSpec] = []
    topic_to_spec: dict[tuple[str, str, str], FileSpec] = {}
    for primary in PRIMARY_ORDER:
        if primary == "项目":
            continue
        primary_questions = by_primary.get(primary, [])
        if not primary_questions:
            continue
        by_secondary: dict[str, list[Question]] = defaultdict(list)
        for question in primary_questions:
            by_secondary[question.secondary].append(question)

        configured = TOPIC_ORDER.get(primary, {})
        secondary_order = list(configured.keys())
        secondary_order += sorted(s for s in by_secondary if s not in configured)
        for secondary in secondary_order:
            secondary_questions = by_secondary.get(secondary, [])
            if not secondary_questions:
                continue
            by_tertiary: dict[str, list[Question]] = defaultdict(list)
            for question in secondary_questions:
                by_tertiary[question.tertiary].append(question)
            configured_tertiaries = configured.get(secondary, [])
            tertiary_order = list(configured_tertiaries)
            tertiary_order += sorted(t for t in by_tertiary if t not in configured_tertiaries)
            tertiary_order = [t for t in tertiary_order if t in by_tertiary]

            if len(secondary_questions) > 100:
                batches = [[t] for t in tertiary_order]
            else:
                batches = [tertiary_order]

            for tertiaries in batches:
                filename = file_name_for(primary, secondary, tertiaries)
                path = f"{primary}/{filename}"
                spec = FileSpec(
                    path=path,
                    title=title_for(primary, secondary, tertiaries),
                    link_title=title_for(primary, secondary, tertiaries),
                    primary=primary,
                    secondary=secondary,
                    tertiaries=list(tertiaries),
                    kind="topic",
                )
                specs.append(spec)
                for tertiary in tertiaries:
                    key = (primary, secondary, tertiary)
                    if key in topic_to_spec:
                        raise ValueError(f"duplicate topic mapping: {key}")
                    topic_to_spec[key] = spec

    paths = [spec.path for spec in specs]
    if len(paths) != len(set(paths)):
        duplicates = [p for p, c in Counter(paths).items() if c > 1]
        raise ValueError(f"duplicate file paths: {duplicates}")
    return specs, topic_to_spec


def build_project_specs(
    kept: list[Question],
    project_infos: dict[str | None, ProjectInfo],
) -> list[FileSpec]:
    project_questions = [q for q in kept if q.primary == "项目"]
    by_type: dict[str, list[Question]] = defaultdict(list)
    for question in project_questions:
        by_type[question.project_type or OTHER_PROJECT_TYPE].append(question)

    specs: list[FileSpec] = []
    for project_type in PROJECT_TYPE_ORDER:
        questions = by_type.get(project_type, [])
        if not questions:
            continue
        filename = PROJECT_TYPE_FILES[project_type]
        spec = FileSpec(
            path=f"项目/{filename}",
            title=f"项目：{project_type}",
            link_title=project_type,
            primary="项目",
            secondary="通用",
            tertiaries=[],
            kind="project",
            project_type=project_type,
        )
        spec.project_infos = [
            info
            for info in project_infos.values()
            if info.project_type == project_type
        ]
        specs.append(spec)

    covered = sum(len(by_type.get(project_type, [])) for project_type in PROJECT_TYPE_ORDER)
    if covered != len(project_questions):
        raise ValueError(f"project coverage mismatch: {covered} != {len(project_questions)}")
    return specs


def assign_questions(
    kept: list[Question],
    normal_specs: list[FileSpec],
    topic_to_spec: dict[tuple[str, str, str], FileSpec],
    project_specs: list[FileSpec],
) -> None:
    project_spec_by_type = {spec.project_type: spec for spec in project_specs}
    for question in kept:
        if question.primary == "项目":
            spec = project_spec_by_type.get(question.project_type or OTHER_PROJECT_TYPE)
            if spec is None:
                raise ValueError(f"no project spec for {question.qid} ({question.project_type})")
        else:
            spec = topic_to_spec.get((question.primary, question.secondary, question.tertiary))
            if spec is None:
                raise ValueError(
                    f"no file spec for {question.qid} "
                    f"({question.primary}/{question.secondary}/{question.tertiary})"
                )
        spec.questions.append(question)


# ---------------------------------------------------------------------------
# Parent / child structure
# ---------------------------------------------------------------------------


def build_edge_support(
    mapping_rows: Iterable[dict],
    mapping_by_atom: dict[str, dict],
    kept_qids: set[str],
) -> dict[tuple[str, str], set[str]]:
    """Return child-atom sets for each explicit (child, parent) edge.

    Keeping the atom ids (not just a count) lets the builder nest a merged
    question only when *all* of its source atoms were follow-ups of the same
    parent.  A merged question with one follow-up source and many independent
    sources is a general question, not a child of that one context.
    """

    support: dict[tuple[str, str], set[str]] = defaultdict(set)
    for row in mapping_rows:
        child = row["question_id"]
        if child not in kept_qids:
            continue
        for parent_atom in row.get("followup_of_atom_ids") or []:
            parent_row = mapping_by_atom.get(parent_atom)
            if parent_row is None:
                continue
            parent = parent_row["question_id"]
            if parent == child or parent not in kept_qids:
                continue
            support[(child, parent)].add(row["atom_id"])
    return support


def group_key(question: Question) -> str:
    if question.primary == "项目":
        return question.project_key or "__none__"
    return question.tertiary


def compute_parent_map(
    spec: FileSpec,
    edge_support: dict[tuple[str, str], int],
) -> tuple[dict[str, str], dict[str, str]]:
    """Return (rendered_parent, direct_parent).

    Rendered parent is always a top-level root, so the Markdown only ever has
    one level of nesting.  This avoids fragile deep nested numbering while
    preserving the original explicit follow-up grouping.
    """

    by_qid = {q.qid: q for q in spec.questions}
    candidates: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for (child, parent), child_atoms in edge_support.items():
        if child not in by_qid or parent not in by_qid:
            continue
        if group_key(by_qid[child]) != group_key(by_qid[parent]):
            continue
        # Only nest when every atom of the child came from a follow-up of
        # this parent.  Otherwise the merged standard question is broader than
        # the one interview context and belongs at the top level.
        if len(child_atoms) < by_qid[child].atom_count:
            continue
        candidates[child].append((len(child_atoms), parent))

    selected: dict[str, str] = {}
    selected_support: dict[str, int] = {}
    for child, options in candidates.items():
        options.sort(key=lambda item: (-item[0], -by_qid[item[1]].frequency, item[1]))
        selected[child] = options[0][1]
        selected_support[child] = options[0][0]

    parent: dict[str, str] = {}
    for child in sorted(selected, key=lambda qid: (-selected_support[qid], qid)):
        candidate = selected[child]
        cursor = candidate
        cycle = False
        seen: set[str] = set()
        while cursor in parent:
            if cursor == child:
                cycle = True
                break
            if cursor in seen:
                cycle = True
                break
            seen.add(cursor)
            cursor = parent[cursor]
        if not cycle and cursor == child:
            cycle = True
        if not cycle:
            parent[child] = candidate

    def root_of(qid: str) -> str:
        seen: set[str] = set()
        while qid in parent:
            if qid in seen:
                return qid
            seen.add(qid)
            qid = parent[qid]
        return qid

    rendered_parent: dict[str, str] = {}
    direct_parent: dict[str, str] = {}
    for child in selected:
        root = root_of(child)
        direct_parent[child] = selected[child]
        if root != child:
            rendered_parent[child] = root
    return rendered_parent, direct_parent


# ---------------------------------------------------------------------------
# Heading construction
# ---------------------------------------------------------------------------


def sort_key(question: Question) -> tuple[int, int, int, int, str]:
    """Learning-logic order inside a heading.

    Stage is the main axis (the heading already fixes it for large files).  The
    second axis puts definitions / composition questions before detailed
    implementation questions, then frequency and length act as stable, useful
    tie-breakers.
    """

    text = question.text
    if re.search(r"^(什么是|是什么|介绍一下|介绍|理解|谈谈|讲讲|说一下|解释一下|概念)", text) or re.search(
        r"概念|定义|含义|是什么", text
    ):
        concept = 0
    elif re.search(r"为什么需要|为什么要有|解决什么问题|解决什么|用来做什么|做什么|干什么|作用|价值|意义|优缺点|区别|差异|有哪些|包含|包括|组成|模块|分类|类型|方式|方法|参数|优势|局限|缺点|优点|难点|挑战", text):
        concept = 1
    elif re.search(r"了解|知道|用过|接触过", text):
        concept = 2
    else:
        concept = 3
    return (question.stage, concept, -question.frequency, len(text), question.qid)


def sort_roots_by_cluster(
    spec: FileSpec,
    roots: list[Question],
    children: dict[str, list[Question]],
) -> list[Question]:
    """Group roots by concrete topic, then keep the learning order in each group.

    A root and its follow-up children form one unit.  The cluster key is chosen
    from the unit's text; children always stay attached to their root.  Files
    without a useful rule map fall back to the normal learning-logic order.
    """

    if spec.kind == "project" or spec.primary == "编程题":
        return sorted(roots, key=sort_key)

    groups: dict[str | None, list[Question]] = defaultdict(list)
    for root in roots:
        child_list = children.get(root.qid, [])
        unit_text = root.text
        if child_list:
            unit_text += " " + " ".join(child.text for child in child_list)
        key = cluster_key(spec.primary, unit_text)
        root.cluster = key
        for child in child_list:
            child.cluster = key
        groups[key].append(root)

    order_override = CLUSTER_ORDER_BY_FILE.get(spec.path)
    if order_override:
        order_map = {name: index for index, name in enumerate(order_override)}
        ordered_keys = sorted(
            groups,
            key=lambda key: (
                order_map.get(key, len(order_map)),
                key is None,
                key or "",
                min(sort_key(root) for root in groups[key]),
            ),
        )
    else:
        ordered_keys = sorted(
            groups,
            key=lambda key: (
                key is None,
                key or "",
                min(sort_key(root) for root in groups[key]),
            ),
        )

    ordered_roots: list[Question] = []
    for key in ordered_keys:
        ordered_roots.extend(sorted(groups[key], key=sort_key))
    return ordered_roots


def build_cluster_headings(
    spec: FileSpec,
    groups: dict[str | None, list[Question]],
    children_all: dict[str, list[Question]],
) -> None:
    order_override = CLUSTER_ORDER_BY_FILE.get(spec.path)
    if order_override:
        order_map = {name: index for index, name in enumerate(order_override)}
        ordered_keys = sorted(
            groups,
            key=lambda key: (
                order_map.get(key, len(order_map)),
                key is None,
                key or "",
                min(sort_key(root) for root in groups[key]),
            ),
        )
    else:
        ordered_keys = sorted(
            groups,
            key=lambda key: (
                key is None,
                key or "",
                min(sort_key(root) for root in groups[key]),
            ),
        )

    headings: list[Heading] = []
    for key in ordered_keys:
        cluster_roots = sorted(groups[key], key=sort_key)
        children: dict[str, list[Question]] = defaultdict(list)
        for root in cluster_roots:
            values = list(children_all.get(root.qid, []))
            values.sort(key=sort_key)
            if values:
                children[root.qid] = values
        title = key or "其他"
        heading = Heading(
            key=str(key) if key is not None else "__none__",
            title=title,
            roots=cluster_roots,
            children=children,
        )
        for root in cluster_roots:
            root.heading_title = title
            for child in children.get(root.qid, []):
                child.heading_title = title
        headings.append(heading)

    if sum(len(h.roots) + sum(len(v) for v in h.children.values()) for h in headings) != len(
        spec.questions
    ):
        raise ValueError(f"cluster heading coverage mismatch in {spec.path}")
    spec.headings = headings


def build_topic_headings(
    spec: FileSpec,
    edge_support: dict[tuple[str, str], int],
) -> None:
    rendered_parent, direct_parent = compute_parent_map(spec, edge_support)
    by_qid = {q.qid: q for q in spec.questions}
    for question in spec.questions:
        question.render_parent = rendered_parent.get(question.qid)
        question.direct_parent = direct_parent.get(question.qid)

    children_all: dict[str, list[Question]] = defaultdict(list)
    for question in spec.questions:
        if question.render_parent:
            children_all[question.render_parent].append(question)

    if spec.primary != "编程题":
        cluster_groups: dict[str | None, list[Question]] = defaultdict(list)
        for root in (q for q in spec.questions if not q.render_parent):
            unit_text = root.text
            child_list = children_all.get(root.qid, [])
            if child_list:
                unit_text += " " + " ".join(child.text for child in child_list)
            cluster = cluster_key(spec.primary, unit_text)
            root.cluster = cluster
            for child in child_list:
                child.cluster = cluster
            cluster_groups[cluster].append(root)

        has_named_cluster = any(key is not None for key in cluster_groups)
        if spec.path in CLUSTER_HEADING_FILES and has_named_cluster:
            build_cluster_headings(spec, cluster_groups, children_all)
            return

    stage_split = len(spec.questions) > 100 and len(spec.tertiaries) == 1

    def base_heading(question: Question) -> str | int:
        if stage_split:
            return question.stage
        return question.tertiary

    def heading_key(question: Question) -> str | int:
        root_id = question.render_parent
        if root_id:
            return base_heading(by_qid[root_id])
        return base_heading(question)

    grouped: dict[str | int, list[Question]] = defaultdict(list)
    for question in spec.questions:
        grouped[heading_key(question)].append(question)

    if stage_split:
        order: list[str | int] = list(range(len(STAGE_TITLES)))
        title_for_key = lambda key: STAGE_TITLES[int(key)]
    else:
        order = list(spec.tertiaries)
        title_for_key = lambda key: tertiary_title(str(key))

    headings: list[Heading] = []
    for key in order:
        questions = grouped.get(key, [])
        if not questions:
            continue
        roots = [q for q in questions if not q.render_parent]
        children: dict[str, list[Question]] = defaultdict(list)
        for question in questions:
            if question.render_parent:
                children[question.render_parent].append(question)
        for values in children.values():
            values.sort(key=sort_key)
        roots = sort_roots_by_cluster(spec, roots, children)
        heading = Heading(key=str(key), title=title_for_key(key), roots=roots, children=children)
        for root in roots:
            root.heading_title = heading.title
            for child in children.get(root.qid, []):
                child.heading_title = heading.title
        headings.append(heading)

    if sum(len(h.roots) + sum(len(v) for v in h.children.values()) for h in headings) != len(
        spec.questions
    ):
        raise ValueError(f"heading coverage mismatch in {spec.path}")
    spec.headings = headings


def build_project_headings(
    spec: FileSpec,
    edge_support: dict[tuple[str, str], int],
    project_infos: dict[str | None, ProjectInfo],
) -> None:
    rendered_parent, direct_parent = compute_parent_map(spec, edge_support)
    by_qid = {q.qid: q for q in spec.questions}
    for question in spec.questions:
        question.render_parent = rendered_parent.get(question.qid)
        question.direct_parent = direct_parent.get(question.qid)

    grouped: dict[str, list[Question]] = defaultdict(list)
    for question in spec.questions:
        grouped[question.project_key or "__none__"].append(question)

    def project_sort_key(key: str) -> tuple:
        info = project_infos.get(None if key == "__none__" else key)
        return (
            key == "__none__",
            -len(grouped[key]),
            info.display_name if info else "",
            key,
        )

    order = sorted(grouped, key=project_sort_key)
    headings: list[Heading] = []
    number = 0
    for key in order:
        questions = grouped[key]
        if key == "__none__":
            title = "通用项目与研发流程追问"
            background = "以下问题未关联到具体项目背景，保留为通用项目与研发流程追问。"
            info = None
        else:
            info = project_infos.get(key)
            number += 1
            if info and info.display_name:
                title = f"项目{chinese_number(number)}：{info.display_name}"
            else:
                title = f"项目{chinese_number(number)}"
            if info and info.context:
                background = f"项目背景：{info.context}"
            else:
                background = "项目背景：现有数据未提供具体项目背景。"

        roots = [q for q in questions if not q.render_parent]
        roots.sort(key=sort_key)
        children: dict[str, list[Question]] = defaultdict(list)
        for question in questions:
            if question.render_parent:
                children[question.render_parent].append(question)
        for values in children.values():
            values.sort(key=sort_key)
        heading = Heading(
            key=key,
            title=title,
            roots=roots,
            children=children,
            background=background,
        )
        for root in roots:
            root.heading_title = title
            for child in children.get(root.qid, []):
                child.heading_title = title
        headings.append(heading)

    if sum(len(h.roots) + sum(len(v) for v in h.children.values()) for h in headings) != len(
        spec.questions
    ):
        raise ValueError(f"project heading coverage mismatch in {spec.path}")
    spec.headings = headings
    spec.project_count = len([h for h in headings if h.key != "__none__"])


def assign_body_order(spec: FileSpec) -> None:
    order = 0
    for heading in spec.headings:
        for root in heading.roots:
            order += 1
            root.body_order = order
            for child in heading.children.get(root.qid, []):
                order += 1
                child.body_order = order
    if order != len(spec.questions):
        raise ValueError(f"body order mismatch in {spec.path}: {order} != {len(spec.questions)}")
    spec.high_questions = sorted(
        (q for q in spec.questions if q.frequency >= FREQ_THRESHOLD),
        key=lambda q: (-q.frequency, q.body_order),
    )


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------


def render_question_line(question: Question) -> str:
    return f"{anchor_html(question.qid)}{question.text}（{question.frequency} 次出现）"


def render_file(spec: FileSpec) -> str:
    lines: list[str] = [f"# {spec.title}", ""]
    meta = [f"[返回总目录](../README.md)", f"共 {spec.question_count} 道题"]
    if spec.high_count:
        meta.append(f"高频 {spec.high_count} 道")
    if spec.kind == "project":
        meta.append(f"{spec.project_count} 个项目")
    lines.append(" · ".join(meta))
    lines.append("")

    if spec.high_questions:
        lines.extend(
            [
                "## 高频速览",
                "",
                "> 收录本文件中出现至少 3 次的题目，按出现次数从高到低排列。",
                "",
            ]
        )
        for question in spec.high_questions:
            text = escape_link_text(question.text)
            lines.append(
                f"- [{text}（{question.frequency} 次出现）](#{anchor_id(question.qid)})"
            )
        lines.append("")

    lines.extend(["## 题目", ""])
    for heading in spec.headings:
        lines.append(f"### {heading.title}")
        lines.append("")
        if heading.background:
            lines.append(heading.background)
            lines.append("")
        number = 0
        for root in heading.roots:
            number += 1
            lines.append(f"{number}. {render_question_line(root)}")
            # Align the child marker with the parent's content column.  This
            # stays valid when the parent number has two or three digits.
            child_indent = " " * max(4, len(str(number)) + 2)
            for child in heading.children.get(root.qid, []):
                lines.append(f"{child_indent}- {render_question_line(child)}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def readme_link_title(spec: FileSpec) -> str:
    if spec.kind == "project":
        return spec.link_title
    prefix = spec.secondary + "："
    if spec.title.startswith(prefix):
        return spec.title[len(prefix) :]
    return spec.link_title


def render_readme(
    specs: list[FileSpec],
    topic_counts: dict[str, int],
    total_questions: int,
    total_high: int,
) -> str:
    primary_specs: dict[str, list[FileSpec]] = defaultdict(list)
    for spec in specs:
        primary_specs[spec.primary].append(spec)

    lines: list[str] = [
        "# 小红书开发实习面经题库 · 阅读版",
        "",
        (
            f"> {len(topic_counts)} 个主题 · {len(specs)} 个知识点文件 · "
            f"{total_questions} 道标准题 · {total_high} 道高频题"
        ),
        "",
        "本阅读版按知识体系重新组织，题目只保留问题正文与独立原帖出现次数。"
        "原始题库、语义合并与来源映射均未修改。",
        "",
        "## 怎么读",
        "",
        "- **高频速览**：每个文件开头收录该文件中出现至少 3 次的题目，按次数从高到低排列，点击可跳到正文。",
        "- **正文**：按知识点分组，题目按具体主题聚集排列；题目前的编号在同一个知识点内从 1 开始。",
        "- **追问**：有明确来源追问关系的题目，会以子项列在主问题下；子问题仍有自己的出现次数和独立锚点。",
        "- **项目题**：按项目类型和具体项目分组，保留原帖已有的项目背景；没有背景的会明确标注。",
        "",
        "## 学习顺序",
        "",
        "| 顺序 | 主题 | 标准题 | 知识点文件 |",
        "|---:|---|---:|---:|",
    ]

    for index, primary in enumerate(PRIMARY_ORDER, 1):
        count = topic_counts.get(primary, 0)
        if not count:
            continue
        file_count = len(primary_specs.get(primary, []))
        lines.append(f"| {index} | {primary} | {count} | {file_count} |")

    lines.extend(["", "## 主题目录", ""])

    for index, primary in enumerate(PRIMARY_ORDER, 1):
        primary_files = primary_specs.get(primary, [])
        count = topic_counts.get(primary, 0)
        if not count:
            continue
        lines.extend([f"### {index}. {primary}（{count} 题）", ""])

        if primary in {"编程题", "项目"}:
            for spec in primary_files:
                lines.append(
                    f"- [{readme_link_title(spec)}]({spec.path})（{spec.question_count} 题）"
                )
            lines.append("")
            continue

        grouped: dict[str, list[FileSpec]] = defaultdict(list)
        for spec in primary_files:
            grouped[spec.secondary].append(spec)
        for secondary, group in grouped.items():
            lines.append(f"**{secondary}**")
            for spec in group:
                lines.append(
                    f"- [{readme_link_title(spec)}]({spec.path})（{spec.question_count} 题）"
                )
            lines.append("")

    lines.extend(
        [
            "## 说明",
            "",
            "- 题目正文只保留问题与出现次数；出现次数按独立原帖 `post_id` 去重统计。",
            "- 高频速览收录每个文件中出现至少 3 次的题目，不设数量上限。",
            "- 项目题按项目类型与具体项目分组，保留原帖已有背景；缺失背景会明确标注。",
            "- 原始题库、语义合并与来源映射未修改；内部索引和审计结果位于 `_meta/`。",
            "",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main() -> int:
    data = load_data()
    kept, excluded, project_infos = build_questions(data)

    total_standard = len(data["questions"])
    if total_standard != 8740:
        raise ValueError(f"unexpected standard question count: {total_standard}")
    if len(excluded) != 550:
        raise ValueError(f"unexpected excluded question count: {len(excluded)}")
    if len(kept) != 8190:
        raise ValueError(f"unexpected retained question count: {len(kept)}")

    normal_specs, topic_to_spec = build_normal_specs(kept)
    project_specs = build_project_specs(kept, project_infos)
    assign_questions(kept, normal_specs, topic_to_spec, project_specs)
    specs = normal_specs + project_specs

    if sum(spec.question_count for spec in specs) != len(kept):
        raise ValueError("file coverage does not match retained question count")
    qids = [q.qid for spec in specs for q in spec.questions]
    if len(qids) != len(set(qids)):
        raise ValueError("a question was assigned to more than one file")

    edge_support = build_edge_support(
        data["mapping_rows"],
        data["mapping_by_atom"],
        {q.qid for q in kept},
    )

    for spec in normal_specs:
        build_topic_headings(spec, edge_support)
        assign_body_order(spec)
    for spec in project_specs:
        build_project_headings(spec, edge_support, project_infos)
        assign_body_order(spec)

    if sum(spec.high_count for spec in specs) <= 0:
        raise ValueError("no high-frequency questions were selected")

    if READING_DIR.exists():
        shutil.rmtree(READING_DIR)
    READING_DIR.mkdir(parents=True, exist_ok=True)
    meta_dir = READING_DIR / "_meta"
    meta_dir.mkdir(parents=True, exist_ok=True)

    for spec in specs:
        target = READING_DIR / spec.path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(render_file(spec), encoding="utf-8")

    topic_counts: dict[str, int] = defaultdict(int)
    for question in kept:
        topic_counts[question.primary] += 1
    total_high = sum(spec.high_count for spec in specs)
    (READING_DIR / "README.md").write_text(
        render_readme(specs, dict(topic_counts), len(kept), total_high),
        encoding="utf-8",
    )

    # Machine-readable index.  IDs and anchors are deliberately invisible in
    # the reading pages but retained here for traceability and auditing.
    file_order = {spec.path: index for index, spec in enumerate(specs)}
    index_rows: list[dict] = []
    for spec in specs:
        for heading in spec.headings:
            for root in heading.roots:
                for question in [root, *heading.children.get(root.qid, [])]:
                    index_rows.append(
                        {
                            "question_id": question.qid,
                            "question": question.text,
                            "frequency": question.frequency,
                            "atom_count": question.atom_count,
                            "primary": question.primary,
                            "secondary": question.secondary,
                            "tertiary": question.tertiary,
                            "file": spec.path,
                            "heading": question.heading_title,
                            "anchor": anchor_id(question.qid),
                            "parent_question_id": question.render_parent,
                            "direct_parent_question_id": question.direct_parent,
                            "project_id": question.project_id,
                            "project_ids": question.project_ids,
                            "project_type": question.project_type,
                            "cluster": question.cluster,
                            "body_order": question.body_order,
                        }
                    )
    index_rows.sort(key=lambda row: (file_order[row["file"]], row["body_order"]))
    with (meta_dir / "question_index.jsonl").open("w", encoding="utf-8") as fh:
        for row in index_rows:
            fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")

    file_index = [
        {
            "path": spec.path,
            "title": spec.title,
            "link_title": spec.link_title,
            "primary": spec.primary,
            "secondary": spec.secondary,
            "tertiaries": spec.tertiaries,
            "kind": spec.kind,
            "project_type": spec.project_type,
            "questions": spec.question_count,
            "high_frequency": spec.high_count,
            "projects": spec.project_count,
        }
        for spec in specs
    ]
    (meta_dir / "file_index.json").write_text(
        json.dumps(
            {
                "primary_order": PRIMARY_ORDER,
                "excluded_primaries": sorted(EXCLUDED_PRIMARIES),
                "topic_counts": dict(topic_counts),
                "total_questions": len(kept),
                "total_high_frequency": total_high,
                "files": file_index,
                "input_hashes": input_hashes(),
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=False,
        )
        + "\n",
        encoding="utf-8",
    )

    print(f"generated {len(specs)} knowledge files")
    print(f"retained {len(kept)} questions; excluded {len(excluded)}")
    print(f"high-frequency questions: {total_high}")
    print(f"reading edition: {READING_DIR.relative_to(ROOT)}")

    audit_script = ROOT / "scripts" / "audit_reading.py"
    if audit_script.exists():
        subprocess.run([sys.executable, str(audit_script)], check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
