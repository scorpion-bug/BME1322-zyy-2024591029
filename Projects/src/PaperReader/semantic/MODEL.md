# 本地模型与依赖

上游 [intfloat/multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small) · MIT。使用 [Xenova ONNX 转换版](https://huggingface.co/Xenova/multilingual-e5-small/tree/761b726dd34fb83930e26aab4e9ac3899aa1fa78)。下载文件均与该修订版的原站 SHA-256 记录一致。local_e5.py 在新进程加载前再次检查两份文件。

| 文件 | SHA-256 |
| --- | --- |
| onnx/model_quantized.onnx | f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193 |
| tokenizer.json | 0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39 |

本机将两份文件与 local_e5.py 放在同一目录。使用 CPUExecutionProvider、attention mask 平均池化和 384 维归一化向量。依赖安装在 packages 下，版本见 requirements.txt，对应 Windows x64 Python 3.13。分发前请检查模型与依赖的许可文件。
