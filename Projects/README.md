# PaperReader 课程项目复现说明

面向本科生英文论文精读的 Windows 桌面助手，结合 PDF 解析、术语知识网络、BM25、跨语言 E5 检索和 DeepSeek 多轮理解核验。计划书见 [proposal.md](proposal.md)，论文来源及获取方式见 [data.md](data.md)。

## 目录

- src/PaperReader 保存自主实现的桌面启动器、Zotero 定制源码、PDF 工具、检索、智能体及实验程序。上游固定版本、补丁及许可证见 licenses，模型修订见 semantic/MODEL.md。
- src/PaperReader/人工审核记录与修订参考标签 保存本组构造的盲题、签署标签及参考证据，另含历史评价指纹匹配所需字段。原始论文按数据说明获取。
- results 包含四组逐轮指标、逐题评分、最终证据支持率、术语、检索、统计区间及费用。results/figures 保存科研图表；figures 保留原报告中的相对路径。

## 1. 离线复核正式结果

在 project 目录使用 Python 3.8.10 或兼容环境。原统计环境 NumPy 1.24.4、SciPy 1.10.1，绘图使用 Matplotlib 3.7.5。

~~~powershell
python -m pip install -r src/requirements-analysis.txt
python -X utf8 results/check.py
~~~

无需论文或 API。成功时末行显示 PASS 800 paired records, intervals and tests。随机种子 20261223，按论文配对 Bootstrap 抽样 50,000 次并枚举 1,024 种整篇交换。预期数秒至几十秒完成，视 CPU 而定。

| 预期指标 | 全文基线 | 完整系统 |
|---|---:|---:|
| 诊断 F1 | 91.74% | 95.51% |
| 准确率 | 92.00% | 95.50% |
| 证据支持率 | 189/194（97.42%） | 191/196（97.45%） |

术语宏平均 F1 为 47.14%。F1 差值 +3.77 个百分点，95% 区间 −2.65 至 +13.27，p=0.50。

## 2. 准备完整实验

原环境 Windows x64、Python 3.13.12、Node.js v24.17.0、PyMuPDF 1.28.2、ONNX Runtime 1.22.1，本地 E5 在 CPU 上运行。安装 Node 并置于 PATH 后，使用独立 Python 3.13 环境执行下列命令。

~~~powershell
python -m pip install -r src/PaperReader/requirements-experiment.txt
python -X utf8 src/PaperReader/prepare.py
python -X utf8 src/PaperReader/experiments/main.py check
python -X utf8 src/PaperReader/experiments/main.py offline
~~~

prepare.py 根据 papers.csv 获取 20 篇原始 PDF，并下载固定修订的 E5 量化模型与 tokenizer，校验 SHA-256。若出版商文件变更，需从小组取得登记的原版本。check 预期显示 PASS 20 PDFs / 80 questions / 120 terms / 225 references。offline 进行真实检索与模拟推理，通常数分钟，取决于 CPU；模拟预测不计为正式模型成绩。下载文件、模型和运行时由 .gitignore 排除。

## 3. 在线复跑

~~~powershell
python -X utf8 src/PaperReader/experiments/main.py live --split both --rounds 5
python -X utf8 src/PaperReader/experiments/main.py live --split test --rounds 5 --ablation
~~~

按提示设置预算、确认材料发送权限和配置自己的 DeepSeek 密钥。第一条执行开发一轮与测试五轮主对照，第二条另建 full/retrieval/graph 消融批次。原正式消融复用了对应轮次的基线与建图，详见 src/PaperReader/experiments/06_消融实验/run.py。该历史脚本绑定组内原运行目录及预测；新实验建议采用 main.py 并记录新的配置，独立评价新反馈。其他编号目录保留数据整理、双审和统计实现，部分需要组内原始审核与运行档案。已提交的结果直接用 check.py 独立复核。

生成模型 deepseek-flash，temperature=0，关 thinking 和 stream，输出上限 Agent 1024 Token、基线和建图 2048 Token。在线服务版本变化可能导致输出不同。原主实验 1140 次请求，消融新增 640 次，累计估算费用 2.228831 元。单题诊断均时基线 0.70 秒、完整系统 1.87 秒，五轮测试建图总计 200.499 秒。在线全批次预计数分钟至数十分钟，实际取决于服务、网络及设备。

## 4. 桌面端

自定义源码在 src/PaperReader/chrome、paper-tools、semantic 和 PaperReader.cs。Zotero 上游编译产物和完整 Windows 运行环境由小组的独立分发包提供，使用与本源码对应的 PaperReader.exe 和 Check.cmd。此课程提交包提供项目源码及固定上游版本、补丁、许可证，未附第三方二进制。完整客户端可在 Windows 10/11 x64 可写目录启动。

## 5. 结果文件

results/results.csv 为四组20行逐轮汇总；means.csv 为均值；decisions.csv 为800条匿名逐题记录；support.csv 及 final_support_records.csv 为最终证据评价；intervals.csv、tests.csv 为配对统计。run_metadata 是原始批次的版本与配置记录，提交包筛选了参考档案并生成新的校验清单，新的运行配置会有所不同。图表生成脚本与结果表一并提供。提交不含原始 PDF、XML、个人文库或密钥。参考文献与许可见 data.md，AI 使用详见 ai-usage.md。
