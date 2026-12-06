# Clinical Agent 后端（mock LLM 版）

辅助医生问诊的 agent 后端。它从 4 家医院的数据库里找到同一个患者，把数据合并起来，算出各项指标和人群百分位，再生成回答和诊断报告。

**所有大模型调用都是 mock**：不连任何真实 API，回答由规则生成，但回答里的每个数字都来自真实的 SQL 查询结果。改动种子数据，回答也会跟着变。

所有患者数据都是合成的。人群百分位的参考人群也是合成的。

---

## 架构：一个阶段对应一个文件

```
① patient information ──► ② filter schema model ──► ③ sql generate model ──► ④ validation ──► ⑤ PostgreSQL ──► ⑥ answer summary
     s1_patient.py           s2_schema.py               s3_sqlgen.py             s4_validate.py    s5_execute.py     s6_summary.py
                             + vector_index.py          (mock Claude)            (sqlglot +        (postgres_fdw     (mock Claude)
                             (schema 向量库)                                      EXPLAIN)          + 百分位)
```

| 阶段 | 做什么 | 文件 |
|---|---|---|
| ① patient information | 用本院 MRN 查出患者，再按「名 + 姓 + 生日 + 性别」完全一致的规则，在 4 家医院找同一个人。同名不同生日、或同姓同生日不同名的记录会被排除 | `app/pipeline/s1_patient.py` |
| ② filter schema + 向量库 | 启动时读取中心库的 `information_schema`，把 4 家医院的每张表（连同字段）和每个指标代码做成向量。mock 大模型先判断问题的意图，再从检索结果里挑出需要的表和指标 | `app/pipeline/s2_schema.py`、`app/vector_index.py` |
| ③ sql generate model | mock Claude 写跨医院 SQL：各医院的同一张表 `UNION ALL` 起来，按各自的 patient_id 过滤，最新值调用 `hub.percentile()` 算百分位 | `app/pipeline/s3_sqlgen.py`、`app/sql_templates.py` |
| ④ validation grammar | 用 sqlglot 解析，然后逐条检查：单条语句、只读、只访问白名单 schema、不调用黑名单函数、每张医院表都按 patient_id 过滤。全部通过后再跑一次 PostgreSQL `EXPLAIN` | `app/pipeline/s4_validate.py` |
| ⑤ 发到 PostgreSQL | 在只读事务里执行，带语句超时。中心库通过 `postgres_fdw` 访问 4 家医院库；BMI 和非 HDL 这类派生值，会再生成一条 SQL 去算百分位 | `app/pipeline/s5_execute.py` |
| ⑥ generate answer summary | mock Claude 根据合并后的 Facts（不是原始数据行）写回答或诊断报告，每个数值都注明来源医院和日期 | `app/pipeline/s6_summary.py`、`app/mock_responses.py` |

每个接口都会返回 `pipeline` 字段，里面是每个阶段的耗时、摘要、SQL、校验结果和 mock 模型的 prompt。前端把它显示在每条回答下面的「How I got this」里。

### 数据库（happy path：4 家医院都用 PostgreSQL，表结构完全一样）

```
uw_medicine ─┐
swedish ─────┤  postgres_fdw     ┌─ agent_hub（中心库）
evergreen ───┼─────────────────► │  uw.* / swedish.* / evergreen.* / vmason.*   ← 外部表
virginia_mason┘                   │  hub.hospitals      医院目录
                                  │  hub.ref_population 参考人群（合成）
                                  └  hub.percentile()   百分位函数
```

- 每家医院库都有同一个 `ehr` schema，包含这些表：`patients`、`encounters`、`observations`、`diagnoses`、`medications`、`social_history`。
- 中心库用 `IMPORT FOREIGN SCHEMA` 把它们分别挂成 `uw.*`、`swedish.*` 等，所以一条 SQL 就能跨 4 个库查询。
- 这就是你图里说的「跨库连接」。如果医院用的是别的数据库，SQL Server 对应 Linked Server，Oracle 对应 DB Link，MySQL 可以用 `mysql_fdw` 挂到这个中心库上。
- API 连接时用只读角色 `agent_reader`，中心库连医院库时用只读角色 `hospital_reader`。

---

## 运行

### 方式一：Docker（推荐）

```bash
docker compose up --build
# 打开 http://localhost:8000
```

数据库第一次启动时会自动建好 4 家医院库和中心库，并写入种子数据。如果想重置数据，运行 `docker compose down -v`。

### 方式二：本机 PostgreSQL 16（不用 Docker）

需要本机装有 PostgreSQL 16（自带 `postgres_fdw`），并且以超级用户运行建库脚本：

```bash
# 1. 建库（中心库通过 unix socket 连医院库；本机 pg_hba 的 local 需要是 trust）
PGHOST=/var/run/postgresql PGUSER=postgres FDW_HOST=/var/run/postgresql bash db/setup.sh

# 2. 启动 API
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export DATABASE_URL="postgresql://agent_reader:agent_reader@localhost:5432/agent_hub"
uvicorn app.main:app --reload --port 8000
```

### 测试

```bash
pytest -q     # 共 16 个测试：SQL 校验拦截、跨院身份匹配、数据合并、6 种问题意图
```

---

## 接口

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/` | EHR 页面加 agent 组件，打开时已经填好真实查询的数据 |
| GET | `/api/health` | 数据库和 schema 向量库的状态 |
| GET | `/api/patients/{mrn}/context` | Indicators 和 Sources 页的数据：原始数据、来源、合并发现、诊断报告 |
| GET | `/api/patients/{mrn}/report` | 只取诊断报告 |
| POST | `/api/agent/chat` | 追问。请求体：`{"messages":[{"role":"user","content":"..."}],"mrn":"004417285"}` |

```bash
curl -s localhost:8000/api/agent/chat -H 'content-type: application/json' \
  -d '{"messages":[{"role":"user","content":"Why is she so tired?"}],"mrn":"004417285"}'
```

返回：`{reply, citations, intent, pipeline:[6 个阶段]}`

mock 模型能识别的问题意图：

| 意图 | 示例问题 |
|---|---|
| fatigue | Why is she so tired? |
| outside | What changed at outside hospitals? |
| metabolic | Explain metabolic syndrome criteria |
| cv | What is her cardiovascular risk? |
| plan | Draft an assessment & plan |
| lookup | 问具体指标，比如 "ldl trend"，通过向量检索找到对应指标 |
| summary | 以上都不匹配时，返回概要 |

---

## 以后换成真实的 Claude

只需要改 `app/llm.py`。新写一个类，实现同样的 `call(task, prompt, **inputs)` 方法：把 `prompt` 发给模型，解析模型返回的 JSON，放进 `LLMResult.output`。然后把文件末尾的 `llm = MockLLM()` 换成你的类。

各个任务需要返回的字段：

| task | 返回 |
|---|---|
| `route` | `{intent, retrieval_query}` |
| `filter_schema` | `{intent, codes, tables, reason}` |
| `write_sql` | `{queries:[{name, purpose, sql}]}` |
| `summarize` | `{reply, citations}` |
| `report` | `{lead, conditions, steps, findings}` |

真实模型写出来的 SQL 同样要经过 ④ 校验，这一层不用改。

## 加一家医院

1. 新建一个库，执行 `db/sql/hospital_schema.sql`，再导入这家医院的数据。
2. 在 `agent_hub` 里依次执行：`CREATE SERVER`、`CREATE USER MAPPING`、`CREATE SCHEMA xxx`、`IMPORT FOREIGN SCHEMA ehr FROM SERVER ... INTO xxx`，最后往 `hub.hospitals` 插一行。
3. 把这个 schema 名加进 `s4_validate.py` 的 `ALLOWED_SCHEMAS`。

## 目录

```
app/
  main.py               FastAPI 接口，托管前端页面，注入启动数据
  llm.py                LLM 接口和 MockLLM
  mock_responses.py     mock 模型写的回答和报告（规则化，数字来自查询）
  sql_templates.py      mock SQL 模型生成的 SQL 形态
  vector_index.py       schema 向量库（哈希词袋 + 字符三元组，可换成 pgvector）
  facts.py              查询结果 → 合并后的患者视图 + 派生计算
  clinical.py           BMI、血压分级、eGFR（CKD-EPI 2021）、转铁蛋白饱和度、代谢综合征、AHA PREVENT
  frontend_adapter.py   转成前端 window.ClinicalAgent 需要的格式
  catalog.py            指标代码、显示名、检索用同义词
  pipeline/             s1 – s6 六个阶段
  static/index.html     前端页面（和 artifact 同一份，后端托管时自动换成真实数据）
db/
  setup.sh              建 4 家医院库 + 中心库
  init/00_setup.sh      Docker 首次启动时自动调用
  sql/                  表结构、各医院种子数据、中心库（fdw、参考人群、百分位函数）
tests/                  pytest
```
