# AIRecoveryAgent V1

## 概述
这份文档说明 OAS 第一版 AI 接入的实现范围、工作原理、配置方式、操作步骤，以及当前仍需要验证和补强的事项。

第一版目标不是让大模型接管整个脚本，而是在现有规则系统失败时提供受限兜底能力。当前只覆盖两个低频入口：

- 未知页面恢复
- 异常诊断增强

主流程仍然由模板匹配、OCR、页面图导航和任务脚本负责。

## 第一版实现总结
本次实现新增了一个受限的 `AIRecoveryAgent`，核心改动如下：

- 新增 AI 配置模型，挂在 `global_game.ai`
- 新增 AI 模块，包含：
  - 多模态请求客户端
  - 结构化决策类型
  - 受限动作执行与置信度校验
  - 样本沉淀记录器
- 在 `GameUi.ui_get_current_page()` 中增加未知页面 AI 兜底
- 在 `Script.exception_handler()` 中增加异常诊断 AI 兜底
- 将 AI 决策样本沉淀到 `log/ai/`
- 新增离线回放评估脚本 `dev_tools/ai_replay_eval.py`

相关代码入口：

- [module/ai/agent.py](/Users/chuancheng/IdeaProjects/OnmyojiAutoScript/module/ai/agent.py)
- [module/ai/client.py](/Users/chuancheng/IdeaProjects/OnmyojiAutoScript/module/ai/client.py)
- [tasks/GameUi/game_ui.py](/Users/chuancheng/IdeaProjects/OnmyojiAutoScript/tasks/GameUi/game_ui.py)
- [script.py](/Users/chuancheng/IdeaProjects/OnmyojiAutoScript/script.py)
- [tasks/GlobalGame/config_ai.py](/Users/chuancheng/IdeaProjects/OnmyojiAutoScript/tasks/GlobalGame/config_ai.py)

## 工作原理
### 1. 规则优先，AI 只做 fallback
系统先走原有规则：

- 模板匹配
- OCR
- `PageRegistry` 页面识别
- 任务脚本里的显式流程控制

只有在规则无法处理时才触发 AI。

### 2. 未知页面恢复
触发条件：

- `ui_get_current_page()` 在限定时间内无法识别当前页面
- 现有 `try_close_unknown_page()` 没有成功恢复

AI 会收到：

- 当前任务名
- 当前截图
- 已知页面列表
- 一组安全候选动作

AI 只能从候选动作里选一个，不允许输出自由坐标。当前允许的结果主要是：

- `click_candidate`
- `wait`
- `request_human_takeover`
- `no_action`

### 3. 异常诊断增强
触发条件：

- 原有 `PostDiagnotor` 未识别出已知问题
- 当前仍有有效截图

AI 会收到：

- 当前任务名
- 异常类型
- 当前截图
- 最近少量点击记录

AI 返回受限诊断结果，例如：

- `soul_overflow`
- `network_error`
- `maintenance_popup`
- `update_popup`
- `stuck_loading`
- `unexpected_reward_popup`
- `battle_interrupted`
- `unknown`

诊断结果再映射回现有恢复动作：

- `task_call`
- `goto_main`
- `restart_game`
- `request_human_takeover`
- `wait`

### 4. 样本沉淀
当 AI 成功返回结构化决策时，会把样本落到 `global_game.ai.sample_dir` 指定目录，默认是 `./log/ai`。

每个样本目录包含：

- `screenshot.png`
- `metadata.json`

`metadata.json` 里包含：

- 场景名
- 输入上下文
- 候选动作或异常信息
- 模型原始结构化决策
- `human_label` 人工标注字段

### 5. 人工标注字段
从这一版开始，每个样本的 `metadata.json` 会预留 `human_label` 字段，默认结构如下。

未知页面样本：

```json
{
  "human_label": {
    "labeled": false,
    "action": "",
    "candidate_key": "",
    "notes": ""
  }
}
```

异常诊断样本：

```json
{
  "human_label": {
    "labeled": false,
    "category": "",
    "action": "",
    "target_task": "",
    "notes": ""
  }
}
```

标注规则：

- `labeled=true` 表示该样本已经过人工确认
- `action` 填最终认为正确的受限动作
- `candidate_key` 只用于 `unknown_page`
- `category` 和 `target_task` 只用于 `exception_diagnosis`
- `notes` 可记录为什么这么判

## 配置说明
配置路径：

- `global_game.ai`

当前支持的主要字段：

- `enable`
- `provider`
- `model`
- `api_base`
- `api_key`
- `timeout_seconds`
- `max_retries`
- `min_confidence`
- `unknown_page_enable`
- `exception_diagnosis_enable`
- `dry_run`
- `log_payload`
- `record_samples`
- `sample_dir`

建议首期配置：

```json
{
  "global_game": {
    "ai": {
      "enable": true,
      "provider": "openai_compatible",
      "model": "your-model-name",
      "api_base": "https://api.openai.com/v1",
      "api_key": "",
      "timeout_seconds": 20,
      "max_retries": 1,
      "min_confidence": 0.7,
      "unknown_page_enable": true,
      "exception_diagnosis_enable": true,
      "dry_run": true,
      "log_payload": false,
      "record_samples": true,
      "sample_dir": "./log/ai"
    }
  }
}
```

也可以用环境变量注入：

- `OAS_AI_API_KEY`
- `OPENAI_API_KEY`
- `OAS_AI_API_BASE`

## 操作说明
### 1. 启用第一版 AI
1. 在配置文件里打开 `global_game.ai.enable`
2. 填好 `model`
3. 配好 `api_key` 或环境变量
4. 首次运行保持 `dry_run=true`

### 2. 先做 dry-run 观察
推荐先只看日志和样本，不执行 AI 动作：

- `dry_run=true`
- `record_samples=true`

这样可以先确认：

- 模型是否稳定返回结构化 JSON
- 决策是否合理
- 样本是否正确落到 `log/ai/`

### 3. 开启真实未知页面恢复
确认 dry-run 决策可信后，再把：

- `dry_run=false`

首阶段建议只用在未知页面恢复，不要立即依赖它处理更多任务分支。

### 4. 回放评估样本
使用回放工具：

```bash
python3.10 dev_tools/ai_replay_eval.py --config template --sample-root ./log/ai --scene all --output ./log/ai/replay_report.json
```

常用参数：

- `--config`：构造 `AIRecoveryAgent` 所用配置名
- `--sample-root`：样本根目录
- `--scene`：`unknown_page`、`exception_diagnosis` 或 `all`
- `--limit`：限制回放数量
- `--output`：输出报告 JSON
- `--only-labeled`：只评估已人工标注样本

输出内容：

- `summary.total`
- `summary.matched_original_decision`
- `summary.matched_original_rate`
- `summary.labeled_total`
- `summary.matched_human_label`
- `summary.matched_human_rate`
- 每个样本的原始决策与当前回放决策对比
- 每个样本的人工真值与当前回放决策对比

推荐人工标注流程：

1. 先用 `dry_run=true` 跑出一批真实样本
2. 人工打开对应目录的 `screenshot.png` 和 `metadata.json`
3. 把 `human_label.labeled` 改成 `true`
4. 填入正确的 `action`、`candidate_key` 或 `category`
5. 再执行带 `--only-labeled` 的回放评估

示例：

```bash
python3.10 dev_tools/ai_replay_eval.py \
  --config template \
  --sample-root ./log/ai \
  --scene all \
  --only-labeled \
  --output ./log/ai/replay_report_labeled.json
```

## 当前实现细节与约束
### 已做的保护
- AI 不是主路径，只在 fallback 场景调用
- 未知页面只允许从安全候选动作中选
- 低置信度结果会被丢弃
- 同一场景指纹会跳过去重，避免循环重复调用
- `dry_run` 可用于无副作用验证
- 兼容部分不支持 `response_format` 的 OpenAI 兼容网关

### 当前没有做的事情
- 没有把 AI 接入高频战斗循环
- 没有允许 AI 输出任意点击坐标
- 没有允许 AI 做多步长链规划
- 没有做人工标注闭环
- 没有做在线指标面板

## 需要验证的事情
### 功能正确性
- 未知页面场景下，AI 是否能稳定返回合法 JSON
- `click_candidate` 是否只会落到候选集合内
- 异常诊断结果是否能正确映射回恢复动作
- AI 超时、报错、返回非法 JSON 时，是否能完全回退到原逻辑

### 运行安全性
- 真实执行时是否出现误关、误返回、误确认
- 同一未知页面是否会重复触发 AI 并造成循环
- `restart_game` 等高风险动作是否过于激进

### 效果评估
- `GamePageUnknownError` 是否下降
- 人工接管率是否下降
- 未知页面恢复成功率是否提升
- 异常场景的恢复成功率是否提升
- 对人工标注真值的离线命中率是否达标

### 工程可用性
- 样本目录是否持续稳定生成
- 回放工具是否能正确读取并输出报告
- 不同 provider 的返回格式差异是否会影响解析
- 线上时延和调用成本是否可接受

## 建议的验证顺序
1. 打开 `enable=true`，保持 `dry_run=true`
2. 观察日志和 `log/ai/` 样本是否正常
3. 用 `dev_tools/ai_replay_eval.py` 回放样本
4. 对高价值样本补人工标注
5. 用 `--only-labeled` 评估人工真值命中率
6. 只对未知页面恢复开启 `dry_run=false`
7. 收集一批真实失败样本后，再决定是否扩展更多场景

## 当前已知限制
- 当前环境未能在本机完成 Python 3.10 语法编译验证，因为系统默认 `python3` 是 3.9，而项目源码本身要求 3.10。
- 人工标注目前还是手工编辑 `metadata.json`，还没有单独的标注 UI 或标注脚本。
- 第一版没有做统一的 AI 指标聚合，更多是样本留档和离线对比。
