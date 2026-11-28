#!/usr/bin/env python3
"""Deterministic topic clusters used only for ordering questions.

The rules do not change, merge, or delete questions.  They choose a stable
cluster key for a question (or a parent question plus its follow-ups), so that
questions about the same concrete subject are numbered next to each other.

Rules are intentionally ordered from specific to general.  The first matching
rule wins.  Files with no useful rule keep the previous learning-logic order.
"""

from __future__ import annotations

import re

# Cluster order override for the mixed data-structure file.  Other files order
# clusters by the first appearance of their members, which preserves the
# existing basic -> advanced progression.
CLUSTER_HEADING_FILES: set[str] = {
    "计算机基础/数据结构-基础结构.md",
    "数据库/MySQL-索引.md",
    "数据库/MySQL-事务.md",
    "数据库/MySQL-锁.md",
    "数据库/MySQL-SQL与优化.md",
    "缓存/Redis-数据结构.md",
    "缓存/Redis-缓存问题.md",
    "缓存/Redis-一致性与补偿.md",
    "计算机网络/传输层-TCP-UDP.md",
    "计算机网络/应用层-HTTP.md",
    "Java/集合-HashMap.md",
    "Java/并发-线程池.md",
    "Java/并发-锁与AQS.md",
    "Spring/核心机制.md",
    "操作系统/进程-进程与调度.md",
    "RAG/检索-召回策略.md",
}

CLUSTER_ORDER_BY_FILE: dict[str, list[str]] = {
    "计算机基础/数据结构-基础结构.md": [
        "数据结构总览",
        "数组与链表",
        "栈",
        "队列",
        "哈希表",
        "布隆过滤器",
        "树",
        "平衡二叉树",
        "红黑树",
        "B+树",
        "跳表",
        "堆",
        "并查集",
        "图",
        "集合与位图",
        "稀疏矩阵",
        "排序与查找",
        "时间复杂度",
    ],
    "数据库/MySQL-索引.md": [
        "索引基础",
        "B+树与索引结构",
        "联合索引与最左前缀",
        "覆盖索引与索引下推",
        "索引失效与优化",
        "表结构设计",
        "SQL基础",
        "MySQL基础",
    ],
    "数据库/MySQL-事务.md": [
        "事务隔离级别",
        "事务与分布式事务",
        "MySQL基础",
        "分库分表",
    ],
    "数据库/MySQL-锁.md": [
        "间隙锁与临键锁",
        "行锁与表锁",
        "死锁",
        "乐观锁与悲观锁",
        "锁机制",
        "事务隔离级别",
        "事务与分布式事务",
        "B+树与索引结构",
        "SQL基础",
        "表结构设计",
        "MySQL基础",
        "分库分表",
    ],
    "数据库/MySQL-SQL与优化.md": [
        "SQL基础",
        "执行计划与SQL优化",
        "索引失效与优化",
        "索引基础",
        "事务与分布式事务",
        "事务隔离级别",
        "表结构设计",
        "分库分表",
        "MySQL基础",
        "B+树与索引结构",
    ],
    "缓存/Redis-数据结构.md": [
        "Redis基础",
        "String类型",
        "List类型",
        "Hash类型",
        "Set类型",
        "ZSet类型",
        "Bitmap与HyperLogLog",
        "底层结构",
        "应用场景",
        "性能与运维",
        "缓存一致性",
    ],
    "缓存/Redis-缓存问题.md": [
        "缓存穿透",
        "缓存击穿",
        "缓存雪崩",
        "大key与热key",
        "过期与淘汰",
        "缓存一致性",
        "性能与运维",
        "应用场景",
        "分布式锁",
        "Redis基础",
        "List类型",
    ],
    "缓存/Redis-一致性与补偿.md": [
        "缓存一致性",
        "高可用与集群",
        "过期与淘汰",
        "应用场景",
        "Redis基础",
        "Lua与原子性",
    ],
    "计算机网络/传输层-TCP-UDP.md": [
        "TCP/UDP",
        "三次握手与四次挥手",
        "TCP拥塞与流量控制",
        "TCP粘包与连接状态",
        "HTTP连接",
    ],
    "计算机网络/应用层-HTTP.md": [
        "HTTP",
        "HTTP版本",
        "HTTP方法",
        "HTTP状态码",
        "Header/Cookie/Session",
        "HTTP缓存",
        "HTTP连接",
        "WebSocket/SSE",
        "跨域",
        "HTTPS/TLS",
        "TCP粘包与连接状态",
    ],
    "Java/集合-HashMap.md": [
        "HashMap",
        "HashMap底层结构",
        "HashMap put与扩容",
        "HashMap线程安全",
        "HashMap对比",
        "版本特性",
        "线程基础",
        "语言基础",
    ],
    "Java/并发-线程池.md": [
        "线程池",
        "线程池参数与流程",
        "阻塞队列",
        "拒绝策略",
        "线程池异常与监控",
        "线程池对比场景",
        "线程基础",
        "锁与并发",
    ],
    "Java/并发-锁与AQS.md": [
        "AQS",
        "synchronized",
        "ReentrantLock",
        "锁升级与对象头",
        "死锁",
        "锁与并发",
        "线程基础",
    ],
    "Spring/核心机制.md": [
        "IoC与Bean",
        "AOP",
        "循环依赖",
        "扩展点",
        "Spring Boot",
        "Spring基础",
    ],
    "操作系统/进程-进程与调度.md": [
        "进程与线程",
        "进程状态与创建",
        "进程调度",
        "进程间通信",
        "线程与协程",
        "Linux命令",
    ],
    "RAG/检索-召回策略.md": [
        "召回策略",
        "向量索引与ANN",
        "多路融合",
        "重排",
        "查询改写",
        "Embedding",
        "切分Chunk",
        "RAG基础",
    ],
}

DATA_STRUCTURE_RULES: list[tuple[str, str]] = [
    ("布隆过滤器", r"布隆|bloom"),
    (
        "哈希表",
        r"哈希表|哈希函数|哈希冲突|哈希算法|哈希碰撞|散列表|hashmap|"
        r"hash\s*表|hash\s*函数|hash\s*冲突|\bhash\b|\bmap\b",
    ),
    ("跳表", r"跳表|skiplist|\bzset\b"),
    ("红黑树", r"红黑树|rb\s*树"),
    ("B+树", r"b\+\s*树|b\+\s*tree|\bb\s*树|\bb\s*tree"),
    ("平衡二叉树", r"平衡树|平衡二叉树|\bavl\b"),
    ("堆", r"堆|优先队列|小根堆|大根堆|最小堆|最大堆|时间堆|时间轮|定时器"),
    ("数组与链表", r"数组|链表|顺序表"),
    ("队列", r"队列"),
    ("栈", r"栈"),
    ("并查集", r"并查集"),
    ("树", r"树"),
    ("集合与位图", r"集合|位图|bitmap"),
    ("图", r"图"),
    ("稀疏矩阵", r"稀疏矩阵|矩阵"),
    ("排序与查找", r"排序|快排|归并|冒泡|二分查找|查找算法"),
    ("时间复杂度", r"时间复杂度|空间复杂度|复杂度"),
    ("数据结构总览", r"数据结构|数据结构和算法"),
    (
        "设计模式",
        r"单例|工厂|观察者|策略模式|责任链|模板方法|代理模式|装饰器|适配器|桥接|"
        r"组合模式|外观|享元|命令模式|状态模式|访问者|中介者|迭代器|建造者|原型模式|"
        r"设计原则|SOLID|依赖倒置|开闭原则|里氏|接口隔离",
    ),
    ("编译原理", r"编译|词法|语法|链接|装载|解释器|JIT|AOT"),
]

JAVA_RULES: list[tuple[str, str]] = [
    ("ConcurrentHashMap", r"concurrenthashmap"),
    (
        "HashMap底层结构",
        r"hashmap.*(底层|结构|原理|数据结构|数组|链表|红黑树|节点)",
    ),
    (
        "HashMap put与扩容",
        r"hashmap.*(put|插入|扩容|负载因子|阈值|resize|rehash|树化|红黑树)",
    ),
    ("HashMap线程安全", r"hashmap.*(线程安全|并发|死循环|fail-fast)"),
    ("HashMap对比", r"hashmap.*(hashtable|区别|对比|linkedhashmap|treemap)"),
    ("HashMap", r"hashmap"),
    ("ArrayList/LinkedList", r"arraylist|linkedlist|\blist\b"),
    ("HashSet/TreeSet", r"hashset|treeset"),
    ("TreeMap/LinkedHashMap", r"treemap|linkedhashmap"),
    (
        "线程池参数与流程",
        r"核心参数|核心线程|最大线程|线程复用|执行流程|工作流程|任务提交|"
        r"execute|submit|线程池.*(参数|流程|原理)",
    ),
    ("拒绝策略", r"拒绝策略|reject"),
    ("阻塞队列", r"阻塞队列|工作队列"),
    ("线程池异常与监控", r"线程池.*(异常|监控|调优|关闭|预热|空闲)"),
    ("线程池对比场景", r"线程池.*(对比|区别|场景|为什么|好处|风险)"),
    ("线程池", r"线程池|threadpoolexecutor|executors"),
    ("ThreadLocal", r"threadlocal"),
    ("AQS", r"\baqs\b|abstractqueuedsynchronizer"),
    ("synchronized", r"synchronized"),
    ("ReentrantLock", r"reentrantlock|reentrantreadwritelock|读写锁"),
    ("锁升级与对象头", r"锁升级|对象头|markword|偏向锁|轻量级锁|重量级锁"),
    ("死锁", r"死锁|活锁|饥饿"),
    ("CAS与原子类", r"\bcas\b|原子类|atomic"),
    (
        "volatile与JMM",
        r"volatile|\bjmm\b|内存可见|指令重排|happens-before|内存屏障",
    ),
    (
        "并发工具",
        r"countdownlatch|cyclicbarrier|semaphore|exchanger|phaser|并发工具",
    ),
    ("Future/CompletableFuture", r"future|completablefuture"),
    ("线程基础", r"线程状态|线程生命周期|线程通信|守护线程|创建线程|线程基础|线程"),
    ("锁与并发", r"锁|并发|线程安全"),
    (
        "垃圾回收算法",
        r"垃圾回收算法|标记清除|复制算法|标记整理|分代收集|可达性|引用计数",
    ),
    ("G1/CMS/ZGC", r"\bg1\b|\bcms\b|\bzgc\b|回收器|收集器"),
    (
        "JVM内存结构",
        r"内存结构|堆|栈|方法区|元空间|程序计数器|本地方法栈|内存模型",
    ),
    ("类加载", r"类加载|双亲委派|classloader"),
    ("JVM调优排查", r"\boom\b|内存泄漏|jstack|jmap|jstat|arthas|调优|排查"),
    ("JVM", r"\bjvm\b|垃圾回收|\bgc\b"),
    ("集合基础", r"集合|容器|迭代器|fail-fast"),
    ("泛型", r"泛型"),
    ("反射", r"反射"),
    ("注解", r"注解"),
    ("异常", r"异常"),
    ("String", r"string|字符串"),
    ("Stream", r"stream|lambda"),
    ("IO/NIO", r"\bnio\b|\bbio\b|\baio\b"),
    ("面向对象", r"面向对象|封装|继承|多态|抽象"),
    ("版本特性", r"jdk|java\s*[0-9]|版本特性|新特性"),
    (
        "语言基础",
        r"语法|关键字|基本类型|自动装箱|拆箱|equals|hashcode",
    ),
]

DATABASE_RULES: list[tuple[str, str]] = [
    (
        "B+树与索引结构",
        r"b\+\s*树|b\+\s*tree|\bb\s*树|\bb\s*tree|索引.*(结构|底层)|"
        r"聚簇索引|非聚簇索引|二级索引|回表",
    ),
    ("联合索引与最左前缀", r"联合索引|组合索引|最左|复合索引"),
    ("覆盖索引与索引下推", r"覆盖索引|索引下推|前缀索引|索引条件"),
    (
        "索引失效与优化",
        r"索引失效|不走索引|索引优化|索引设计|建索引|加索引|索引选择|"
        r"什么时候.*索引",
    ),
    (
        "执行计划与SQL优化",
        r"explain|执行计划|慢查询|\bsql\s*优化|优化器|扫描行数",
    ),
    ("MVCC", r"mvcc|readview|版本链|快照读|当前读"),
    ("事务隔离级别", r"隔离级别|脏读|幻读|不可重复读|事务隔离"),
    ("间隙锁与临键锁", r"间隙锁|临键锁|next-key"),
    ("行锁与表锁", r"行锁|表锁|意向锁"),
    ("死锁", r"死锁|锁等待"),
    ("乐观锁与悲观锁", r"乐观锁|悲观锁"),
    ("锁机制", r"锁|加锁|锁住"),
    ("分库分表", r"分库分表|分表|分库|分片|路由|水平拆分|垂直拆分"),
    (
        "主从复制与日志",
        r"主从|复制|binlog|redo\s*log|undo\s*log|日志|两阶段|xa",
    ),
    (
        "事务与分布式事务",
        r"事务|acid|tcc|saga|outbox|本地消息表|最终一致",
    ),
    ("表结构设计", r"表结构|范式|字段|主键|外键|唯一索引|索引设计"),
    (
        "SQL基础",
        r"\bsql\b|select|join|group\s*by|having|union|子查询|查询语句",
    ),
    ("索引基础", r"索引"),
    ("NoSQL", r"nosql|mongodb|hbase|elasticsearch|\bes\b|neo4j|图数据库"),
    ("MySQL基础", r"mysql|innodb|存储引擎|数据库"),
]

CACHE_RULES: list[tuple[str, str]] = [
    ("缓存穿透", r"穿透"),
    ("缓存击穿", r"击穿"),
    ("缓存雪崩", r"雪崩"),
    ("大key与热key", r"大key|bigkey|热key|hotkey"),
    (
        "缓存一致性",
        r"一致性|双写|延迟双删|cache\s*aside|先删|先更新|对账|补偿|回滚|数据同步",
    ),
    ("分布式锁", r"分布式锁|redlock|看门狗|锁续期"),
    ("持久化", r"持久化|\brdb\b|\baof\b|混合持久化"),
    ("过期与淘汰", r"过期|淘汰|\blru\b|\blfu\b|\bttl\b"),
    ("高可用与集群", r"主从|哨兵|集群|cluster|槽|故障转移|复制"),
    ("Lua与原子性", r"\blua\b|原子性|脚本"),
    ("String类型", r"\bstring\b|字符串|sds"),
    ("Hash类型", r"\bhash\b|哈希类型"),
    ("List类型", r"\blist\b|列表"),
    ("Set类型", r"\bset\b|集合"),
    ("ZSet类型", r"\bzset\b|有序集合"),
    ("Bitmap与HyperLogLog", r"bitmap|hyperloglog|\bgeo\b|\bstream\b"),
    (
        "底层结构",
        r"底层结构|跳表|压缩列表|quicklist|intset|ziplist|字典|渐进式rehash",
    ),
    (
        "性能与运维",
        r"性能|慢查询|pipeline|批量|连接池|内存|碎片|阻塞|单线程|为什么快|运维",
    ),
    ("应用场景", r"应用场景|场景|排行榜|计数器|会话|限流|布隆"),
    ("Redis基础", r"redis|缓存"),
]

NETWORK_RULES: list[tuple[str, str]] = [
    ("HTTP版本", r"http\s*/?\s*[0-9]|http\s*[0-9]|http\s*版本|\bquic\b"),
    ("HTTPS/TLS", r"https|tls|ssl|证书|加密|中间人"),
    ("三次握手与四次挥手", r"三次握手|四次挥手|握手|挥手"),
    (
        "TCP拥塞与流量控制",
        r"拥塞控制|流量控制|滑动窗口|慢启动|快重传|快恢复",
    ),
    (
        "TCP粘包与连接状态",
        r"粘包|拆包|time_wait|close_wait|keep-alive|长连接|短连接",
    ),
    ("TCP/UDP", r"\btcp\b|\budp\b"),
    ("DNS", r"\bdns\b|域名|解析"),
    ("WebSocket/SSE", r"websocket|\bsse\b|server-sent|轮询|流式"),
    ("HTTP状态码", r"状态码|\b[1-5]0[0-9]\b"),
    ("HTTP方法", r"\bget\b|\bpost\b|\bput\b|\bdelete\b|方法|幂等"),
    (
        "Header/Cookie/Session",
        r"header|请求头|响应头|content-type|cookie|session|token|jwt",
    ),
    ("HTTP缓存", r"强缓存|协商缓存|etag|last-modified|cache-control|缓存"),
    ("跨域", r"跨域|cors|同源"),
    ("HTTP连接", r"长连接|keep-alive|管道|连接复用|连接"),
    ("HTTP", r"\bhttp\b"),
    ("网络分层", r"分层|osi|tcp/ip|应用层|传输层|网络层|链路层"),
    ("Web安全", r"xss|csrf|sql注入|攻击|安全"),
]

OS_RULES: list[tuple[str, str]] = [
    (
        "进程间通信",
        r"进程间通信|\bipc\b|管道|共享内存|信号量|消息队列|socket",
    ),
    ("进程调度", r"调度算法|fcfs|sjf|\brr\b|优先级调度|时间片"),
    ("进程状态与创建", r"进程状态|僵尸|孤儿|进程创建|进程切换|上下文切换"),
    ("线程同步", r"同步|互斥|条件变量|生产者消费者"),
    ("线程与协程", r"线程|协程|用户态线程|内核态线程"),
    ("死锁", r"死锁|银行家|活锁|饥饿"),
    (
        "虚拟内存",
        r"虚拟内存|页表|分页|分段|\btlb\b|缺页|页面置换|\blru\b|内存映射",
    ),
    (
        "IO多路复用",
        r"io多路复用|select|poll|epoll|阻塞io|非阻塞io|异步io|零拷贝",
    ),
    ("Linux命令", r"linux|命令|grep|awk|sed|top|ps|netstat|文件|权限"),
    ("内核态", r"内核态|用户态|系统调用|中断|陷阱"),
    ("进程与线程", r"进程|线程"),
]

MQ_RULES: list[tuple[str, str]] = [
    (
        "可靠性与幂等",
        r"不丢|不重|重复消费|幂等|\back\b|确认|事务消息|顺序|积压|延迟|死信|重试",
    ),
    ("Kafka", r"kafka|分区|副本|\bisr\b|offset|消费组"),
    ("RabbitMQ", r"rabbitmq|交换机|路由|死信"),
    ("RocketMQ", r"rocketmq|nameserver|broker"),
    ("MQ原理", r"原理|架构|推拉|存储|刷盘|高可用"),
    ("MQ基础", r"消息队列|\bmq\b"),
]

SYSTEM_RULES: list[tuple[str, str]] = [
    ("秒杀与库存", r"秒杀|抢购|库存|超卖|预扣|扣减"),
    ("订单与支付", r"订单|支付|关单|状态机"),
    ("优惠券与会员", r"优惠券|会员|积分|返点|结算"),
    ("点赞与排行榜", r"点赞|评论|关注|\bfeed\b|排行榜"),
    ("短链与ID", r"短链|短网址|id生成|唯一id|发号"),
    ("限流熔断降级", r"限流|熔断|降级|隔离|雪崩|sentinel"),
    ("分布式锁", r"分布式锁|redlock"),
    (
        "一致性事务",
        r"一致性|分布式事务|\btcc\b|\bsaga\b|outbox|最终一致",
    ),
    (
        "RPC与微服务",
        r"\brpc\b|注册中心|服务发现|负载均衡|网关|微服务",
    ),
    ("缓存与数据库", r"缓存|redis|数据库|分库分表"),
    ("高并发架构", r"高并发|架构|扩容|压测|\bqps\b|性能"),
    ("场景设计", r"场景|设计|方案"),
]

ENGINEERING_RULES: list[tuple[str, str]] = [
    ("测试", r"单元测试|集成测试|测试|mock|\btdd\b|覆盖率|自动化"),
    (
        "Docker/Kubernetes",
        r"docker|容器|镜像|kubernetes|\bk8s\b|部署|发布|ci/cd|jenkins|gitlab",
    ),
    ("Git", r"\bgit\b|分支|merge|rebase|冲突|commit"),
    ("构建", r"maven|gradle|构建"),
    ("前端", r"前端|vue|react|页面|性能|缓存|打包|webpack|vite"),
]

SPRING_RULES: list[tuple[str, str]] = [
    ("IoC与Bean", r"\bioc\b|bean|依赖注入|生命周期|作用域|注入"),
    ("AOP", r"\baop\b|切面|代理|通知|切点"),
    ("循环依赖", r"循环依赖|三级缓存"),
    (
        "扩展点",
        r"扩展点|beanpostprocessor|initializingbean|applicationcontext",
    ),
    ("Spring MVC", r"spring\s*mvc|controller|requestmapping|参数|拦截器"),
    ("事务", r"事务|@transactional|传播|隔离|回滚"),
    ("安全认证", r"安全|认证|授权|\bjwt\b|oauth|sa-token|security"),
    ("Spring Boot", r"spring\s*boot|自动配置|starter|actuator"),
    ("Spring Cloud", r"spring\s*cloud|nacos|feign|gateway|sentinel"),
    ("Spring基础", r"spring"),
]

RAG_RULES: list[tuple[str, str]] = [
    ("切分Chunk", r"chunk|切分|分块"),
    ("Embedding", r"embedding|向量化|向量模型|\bbge\b"),
    (
        "向量索引与ANN",
        r"向量索引|\bann\b|hnsw|\bivf\b|\bpq\b|milvus|faiss|qdrant",
    ),
    ("查询改写", r"查询改写|query|重写|扩展|hyde|多查询"),
    ("多路融合", r"\brrf\b|\bmmr\b|融合|多路"),
    ("重排", r"重排|rerank|cross-encoder"),
    ("召回策略", r"召回|检索|bm25|关键词|稀疏|稠密|混合检索"),
    ("评估", r"评估|ragas|召回率|准确率|忠实度|相关性"),
    ("效果优化与排查", r"效果优化|效果不佳|排查|幻觉|长上下文"),
    ("GraphRAG", r"graphrag|知识图谱|多模态"),
    ("工程实现", r"工程|系统实现|架构|链路"),
    ("RAG基础", r"\brag\b|检索增强"),
]

AGENT_RULES: list[tuple[str, str]] = [
    ("Agent Loop", r"agent\s*loop|循环|终止|死循环|状态机|执行链路"),
    (
        "ReAct与执行模式",
        r"react|plan-and-execute|plan\s*mode|reflection|workflow|执行模式",
    ),
    ("上下文管理", r"上下文|context|压缩|token|窗口|长上下文"),
    ("记忆系统", r"记忆|memory|长期记忆|短期记忆|用户画像"),
    ("工具调用", r"工具调用|tool|function\s*call|工具"),
    ("Skill", r"skill|技能"),
    ("MCP", r"\bmcp\b"),
    (
        "多智能体",
        r"多智能体|multi-agent|planner|executor|critic|协作",
    ),
    ("评估", r"评估|评测|benchmark|指标|judge"),
    ("安全与幻觉", r"安全|幻觉|拦截|权限|鉴权|隐私|危险命令"),
    ("性能与成本", r"性能|成本|token\s*消耗|延迟|并发|吞吐|预算"),
    ("沙箱与运行时", r"沙箱|隔离|运行时|部署"),
    ("意图与路由", r"意图|路由|澄清"),
    ("规划与调度", r"规划|任务拆分|调度"),
    ("Prompt", r"prompt|提示词|cache"),
    ("代码Agent", r"代码\s*agent|coding\s*agent|code\s*agent"),
    ("框架", r"langchain|langgraph|spring\s*ai|框架"),
    ("微调", r"微调|sft|\brl\b|强化学习"),
    ("数据构造", r"数据构造|轨迹|合成|数据集"),
    ("架构与执行链路", r"整体架构|架构|链路|模块|组件|编排"),
    ("Agent基础", r"agent|智能体|harness"),
]

CLUSTER_RULES: dict[str, list[tuple[str, str]]] = {
    "计算机基础": DATA_STRUCTURE_RULES,
    "Java": JAVA_RULES,
    "数据库": DATABASE_RULES,
    "缓存": CACHE_RULES,
    "计算机网络": NETWORK_RULES,
    "操作系统": OS_RULES,
    "消息队列": MQ_RULES,
    "系统设计": SYSTEM_RULES,
    "工程实践": ENGINEERING_RULES,
    "Spring": SPRING_RULES,
    "RAG": RAG_RULES,
    "Agent": AGENT_RULES,
}

_COMPILED = {
    primary: [(name, re.compile(pattern, re.IGNORECASE)) for name, pattern in rules]
    for primary, rules in CLUSTER_RULES.items()
}


def cluster_key(primary: str, text: str) -> str | None:
    for name, pattern in _COMPILED.get(primary, []):
        if pattern.search(text):
            return name
    return None
