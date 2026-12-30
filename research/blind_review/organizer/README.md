# 组织者的离线合卷报告

请先分别收齐 A、B 卷的正式导出文件，再打开比较。仅限锁定的合成案例。两份答卷无法证明身份、独立作答或真人参与。若同一人提交两卷，仍只能把结果理解为两份判断的比较。

在仓库根目录运行以下命令。例中 `private/` 已存在并存有这两份答卷。也可使用仓库外的私有目录。输出请选用新文件名。

```sh
python3.12 -ISB research/blind_review/run.py \
  --panel private/AccessRisk-A-ballot.json private/AccessRisk-B-ballot.json \
  --out private/comparison.json --html private/review.html
```

- `--out` 保存完整的结构化对照。可选的 `--html` 生成单文件报告，用浏览器直接打开即可。两种输出均不带评审理由，仍会反映判断内容，请私下保管。该流程不会改写公开模拟结果。
- **逐单复议** 优先列出有分歧的员工。按编号、岗位、部门或票号搜索当前筛选范围。对照处置和每项权限，再核对签章、工单与回执。两卷都没选的权限省略。暂缓时的空白表示未定。报告只读，不替评审改判。
- **方案对照** 把完全一致且可核对范围的员工计入主分析。相同员工只计一次。暂缓与拆分进入应停检查。切换到 A 卷或 B 卷可以查看参照单份判断时的结果，分母为零的指标不可用。方案效果来自冻结的权限轨迹，未执行实际变更。

`render(rows, cards, answers_a, answers_b)` 接收 `design.load_design()` 的两项结果与 `panel.local_sheet()` 校验的两份答卷，返回 UTF-8 HTML 字节。合卷调用 `business_panel.compare` 和 `assessment.matrix`，按员工编号配对。业务材料仅取 `design.work_order`。页面内联样式和脚本使用内容摘要白名单，默认禁止网络请求。

运行 `python -m pytest -q research/blind_review/organizer` 可用临时构造的判断检查配对、分歧、全暂缓、零分母、无效答卷、文本隔离及内容安全策略。
