# 胶片冲印袋跨语检索数据与决策约定

业务回执含 `route-film` 的结果、各阶段来源版本及隔离计数。

## 请求与状态

查询由 `POST /api/route-film` 或 CLI 的 `route-film` 命令接收。请求示例位于 `sample_data/request.json`。`at` 是观察时刻，接受带时区 ISO 8601。省略时采用服务器 UTC 当前时间。

每个来源版本为不可变快照。`replace` 全量替换，`delta` 依据 `expected` 指定的上一版本应用记录级修改。`operation=remove` 仅用于增量发布。`effective` 指定生效时间，多次操作同一时点时按提交顺序。撤销将旧版本重新激活，旧的发布活动和回执仍可查询。

`starts`（含）和 `ends`（不含）在版本内部限制单条记录的可见区间。无效区间、错误类型和重复 ID 会隔离。未明确允许部分发布时，存在隔离行会终止整个发布。

请求在同一个 SQLite 读快照内选取所有生效版本。各阶段回执记录直接上游的指纹，指纹由渠道、发布流水、来源内容、上游和当次阶段结果计算。

## 来源与业务规则

| 来源 | 字段（必填，问号为可选） | 使用方式 |
|---|---|---|
| `bag_notation` | `trigger` text, `action` text, `skip` integer | 分离工艺词与后接否定词，保留底片宽度并规范全角工艺码。 |
| `lab_aliases` | `label` text, `process` text, `lab` text, `certainty` integer | 较可靠的工作室词典优先，负向工序始终不作为候选。同一冲印袋解析出多个正式工艺时按唯一路线裁决（见下），不允许一袋多路线。 |
| `process_graph` | `origin` text, `target` text, `reversible` flag, `width` integer | 向下查找工艺等价节点，检查重复路径、禁用边以及循环路径。 |
| `chemistry_options` | `process` text, `lab` text, `tray` text, `available` flag, `frames` integer, `turnaround` integer | 按液槽容量和暗房班次筛工序，禁用液槽不被替代工艺的可达性抵消。 |
| `scan_constraints` | `process` text, `scanner` text, `width` integer, `max_dpi` integer, `online` flag | 匹配片宽与实际可达扫描精度，工序合格但机器不适配时无标签。 |
| `lab_ticket` | `process` text, `prefix` text, `desk` text, `active` flag | 按照已批准的工艺码签发交接标签，旧码不可用于当前液槽。 |

### 唯一工艺路线裁决

`lab_aliases` 对袋面所有可解析工艺词只输出一个正式工艺，裁决与标记书写顺序无关：先取该工艺在本暗房（`lab` 精确匹配优先于 `*`）词典中的最高 `certainty`，最高者胜；完全平局时按正式工艺名字典序确定，并在 `arbitration.tiebreak` 标记 `process_name`。被否定词排除的工艺在裁决前移除。袋面存在多个候选时 `reasons.route=multiple_processes_arbitrated`，全部候选及其依据保留在 `arbitration.candidates`。无法解析或全部被否定时不签发工艺（空集回执）。

### 别名来源回读

每个被解析的袋面词在 `provenance` 中记录 `token`、袋面位置 `position`、命中的正式 `process`、词典原文 `label`、词典记录 `alias_id`、所属 `lab` 与 `certainty`。词典版本随 `trace` 中的 `lab_aliases` 修订号与回执一起持久化，交接标签可凭回执回查当时生效的别名规则。别名规则以不可变修订发布：换版只影响生效时点之后的查询，旧回执与旧袋工艺不被改写；发布被拒（隔离行或过期 `expected`）时头部修订不变，仍按原版标签交接。

## 输出

`status=served` 表示已完成裁决。业务空集仍返回一份回执。`result.items` 为按业务顺序选出的对象，`result.reasons` 逐项说明排除或降级。缺失生效版本时返回 `unavailable`，写入遇到过期的 `expected` 返回 HTTP 409。

样例中混入缺字段、空区间和同 ID 上下游冲突。查询使用干净的有效行，隔离内容可通过来源历史回查。
