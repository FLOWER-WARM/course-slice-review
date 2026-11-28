# 本地切片模型微调

这套脚本使用已审核的切片正文进行 QLoRA 监督微调，保存独立适配器，保留原始模型。模型仍需接收对应教材片段；训练不会把任意一本教材完整装进模型，也不等同于已经实现自动章节检索。

教材、数据集、模型权重和运行记录放在被忽略的 `local-model/` 下，不提交到 GitHub。

## 环境

使用独立 Python 环境。先按本机显卡和驱动安装 GPU 版 PyTorch，再安装训练依赖。脚本会拒绝意外使用 CPU 进行训练。

```powershell
python -m venv local-model/train-env
local-model/train-env/Scripts/python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cu126
local-model/train-env/Scripts/python.exe -m pip install -r scripts/local-model-requirements.txt
```

下载官方 `Qwen/Qwen3.5-4B` 的 Transformers 权重和 tokenizer，核对来源与校验值。现有 Ollama GGUF 文件不能直接作为本脚本的训练权重。

仅训练文本时，可先提取原始文本权重；这一步保留张量数值，排除未使用的视觉编码器：

```powershell
local-model/train-env/Scripts/python.exe scripts/prepare-qwen35-text.py --source local-model/train-base/Qwen3.5-4B --output local-model/train-base/Qwen3.5-4B-text
```

## 数据

数据目录中准备 `train.jsonl`、`validation.jsonl`，每行结构如下，内容替换为本地已审核材料：

```json
{"id":"node-id","path":["课程","章节","知识点"],"source_pages":[1],"messages":[{"role":"system","content":"仅依据教材生成切片正文。正文语言与对应教材段落一致，标题及知识路径可用其他语言。"},{"role":"user","content":"完整知识路径：课程 / 章节 / 知识点\n教材候选原文：\n[教材原文]"},{"role":"assistant","content":"[审核后的正文]"}]}
```

按章节或教材页隔离训练和验证数据，排除重复节点、空答案和对应关系尚不清楚的样本。错误初稿可另外保存为纠错记录，本脚本只对审核后的正文计算监督损失，不执行 DPO 或强化学习。助手审核样本仍需学科人员复核。

训练样本中的【内容】语言按教材正文决定。英文原文配英文答案，中文原文配中文答案，中英混排按对应段落保留原语言。标题与知识路径可使用不同语言。 生成器对能够明确识别的英文或中文教材片段补充语言提示。检测到正文与原文的语言明显冲突时会重试一次，仍冲突的结果留空供检查。混排或识别不明确时仍按段落语言提示生成。验证应包含教材与标题语言不同的输入，逐条核对正文语言、公式、定理条件和原书例子。

## 训练和检查

```powershell
local-model/train-env/Scripts/python.exe scripts/train-local-slicer.py --dataset-dir local-model/training-run --base-model-dir local-model/train-base/Qwen3.5-4B-text --epochs 2
```

继续训练已有 LoRA 时传入 `--initial-adapter <已有适配器目录>`，并为新一轮设置独立的 `--dataset-dir`，避免覆盖上一轮结果。

可用 `--probe-ids id1,id2` 指定对照节点，保存训练前后的实际生成结果，并标注它们属于训练集还是验证集。`--probe-max-tokens` 和 `--probe-max-seconds` 控制检查的长度和时限；标为截断的结果不能作为完整切片验收。脚本先测基线，再逐轮训练和验证，分别保存每轮适配器，并按验证损失选择输出到 `adapter/`。`training-report.json` 记录验证损失、优化步数和权重变化。

验证损失下降不能证明内容完全正确。还应对照教材检查实际生成中的概念、条件、否定词、分类及遗漏，并检查骨架生成器回填和 Word 导出。仅在同一门课程评估时，不能据此声称已获得跨课程能力。验证未改善的适配器应保留为实验产物，继续使用原模型。

## 通过本机接口使用适配器

Windows 下使用 Transformers 参考内核逐字生成可能较慢。可安装当前官方 [llama.cpp](https://github.com/ggml-org/llama.cpp/releases) 的转换工具及适合本机 GPU 的运行时，将适配器转换为 GGUF：

```powershell
local-model/train-env/Scripts/python.exe path/to/llama.cpp/convert_lora_to_gguf.py --base local-model/train-base/Qwen3.5-4B-text --outfile local-model/training-run/slicer-lora.gguf --outtype f32 local-model/training-run/adapter
```

使用与训练基座对应的 GGUF，核对架构、张量名称、形状及注意力头排列。先运行 `llama-server --list-devices`，再填写实际设备名；下面的 `Vulkan1` 为示例：

```powershell
python scripts/serve-local-slicer-native.py --llama-server path/to/llama-server.exe --base-gguf local-model/base.gguf --lora-gguf local-model/training-run/slicer-lora.gguf --device Vulkan1
```

也可使用 Transformers 参考服务：

```powershell
local-model/train-env/Scripts/python.exe scripts/serve-local-slicer.py --base-model-dir local-model/train-base/Qwen3.5-4B-text --adapter-dir local-model/training-run/adapter
```

在工具的 API 配置中填入完整接口地址 `http://127.0.0.1:11436/v1/chat/completions`，模型 ID 为 `course-slice-qwen35-4b-v1`，本机无密钥服务的 API Key 可留空。页面支持本机回环地址的 HTTP，远程服务继续使用 HTTPS。上述服务只监听本机，保留 Ollama 原模型接口。


## 事实项验收

把已对照原页修订的正文加入训练集，记录教材标识和实际用到的 PDF 页。相邻小节可作为干扰原文保留在输入中，答案只覆盖目标小节。教材名相同但版本不同的附件可在样本里指定不同的 `source_id`。训练脚本检查训练和验证之间的样本 ID 及来源页重叠。旧样本未设置 `source_id` 时，按路径前两级标识来源。

续训前后至少检查章节归属、数字与单位、范围方向和关键遗漏。将核验规则保存在本地 JSON 中。下面使用自编测试材料示意，包含基准表达式和需要拒绝的相邻小节事实。

```json
[{"id":"local-01","required":["不超过[ ]*8[ ]*米"],"forbidden":["至少[ ]*8[ ]*米","通勤时间"]}]
```

```powershell
python scripts/check-slice-probes.py local-model/试跑/rubric.json local-model/试跑/baseline-generations.json local-model/试跑/updated-generations.json
```

规则检查拒绝缺项、空正文和截断输出。正则规则应允许原意一致的常见表达，参与发布判断的关键项仍需对照教材人工复核。

## 双教材课程试跑（2026-11-28）

本次扫描教材课程在本地生成并复核了 421 片，二次检查又修订 16 片。发现的问题包括 OCR 漏掉数值中的零、模型反转距离上限、相邻小节内容串入，以及章节正文仅抓到局部。教材在图谱里的层级也有与书中目录不一致的案例。扫描 PDF 需先取得 OCR 正文，多教材模式可在教材列表将 OCR 文件和对应二级节点绑定。

以 v3 适配器为起点，在本地选 8 条复核样本做 1 轮续训，另用另一教材的 3 条样本做留出验证。2 个优化步后，留出平均 NLL 从 2.3329 降至 2.2797。前后各跑了 2 条自由生成探针，均达到 230 token 上限并截断，校址距离和末排距离两项未通过完整输出验收。本次适配器作为本地实验候选，默认仍为 v3。教材、样本、权重和生成结果留在本地。
