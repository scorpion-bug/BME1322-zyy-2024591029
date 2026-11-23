# HW4 独立核验

在仓库根目录运行：

```powershell
python assignment4/verification/verify_hw4.py --data-dir assignment4-data --results-dir assignment4
```

将课程数据目录放在仓库根目录，使用作业 requirements.txt 中的 NumPy 和 scikit-learn。脚本核对固定五折、保存的模型指标及剪枝树结构，并对照连续分数和硬标签的 AUC。
