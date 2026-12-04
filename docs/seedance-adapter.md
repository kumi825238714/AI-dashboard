# Seedance 模型能力及素材接入

工作台在本机生成中文提示词。只有账户已配置、实测回执有效的档位才进入模型选择框。没有配置时，可以保存含逐项修复建议的草稿。所有命令均由本机管理员执行。下面的 `DB` 指向要使用的本地看板数据库，`MODEL_ID` 与 `TASK_ID` 取自接入平台的真实记录。

## 从北京方舟核对已有任务

在服务进程和登记命令的环境中配置服务端 `ARK_API_KEY`，用 `SEEDANCE_MODEL_IDS` 登记获准使用的实际型号，多个型号用逗号分隔。选择运营平台留存的一次成功创建操作。账务和任务列表中只有一个任务 ID 时，仍需要找到对应创建请求才能知道当时用了哪些输入。把同一次操作的原始请求体放入 JSON 的 `request`，创建接口的原始返回对象放入 `response`。该文件留在本地，适配器只向方舟发送任务 ID 和服务端认证头。

将实际发起请求的平台服务器的归档以只读导出或只读挂载提供给本机，服务端配置 `SEEDANCE_ARK_ARCHIVE_ROOT` 指向该受信目录。该目录及其下方路径须无写权限，文件和目录须为实体路径。请核实归档来源后设置此信任目录。普通手工文件仍可核对官方回显的时长、型号、比例、分辨率和音频参数，命令会返回 `partial`。普通文件不能证明原请求的输入模式，模型选择框不会据此开放。原平台能签发既有任务回执时，也可使用下节的离线验签。

```sh
python3 -m intelligence.seedance_registry --db "$DB" verify-ark "$TASK_ID" "$ARCHIVED_EXCHANGE"
python3 -m intelligence.seedance_registry --db "$DB" status
```

适配器通过固定的 HTTPS 端点执行一次 GET，核对创建回执中的任务 ID、任务成功状态、正式视频产物、模型、时长、比例、分辨率和音频开关。它接受明确指定并在结果中返回的参数。标准适配仅登记实际归档的纯文本输入和单镜头组合。既有任务的归档应来自同一接入平台的服务端操作日志。资料不全可补充其他既有成功任务。参考输入、中文语音、口型匹配或多镜头效果需要下节所述的接入平台验证。方舟的时长回显是所请求的整秒档位；交付剪辑可再核对实际文件帧数。[查询视频生成任务](https://docs.volcengine.com/docs/ark/get-video-generation-task-api?lang=zh) · [创建视频生成任务及字段](https://docs.volcengine.com/docs/ark/create-video-generation-task-api?lang=zh)

## 从已受信的接入平台导入成功回执

以下是看板提供的本地适配契约。须由实际接入平台的服务端验证器根据账户成功任务、当时的参数和结果签发。它可在已有内部平台与本机之间离线传递。看板未配置任何预设档位。真实部署所用的签名密钥及生产回执与测试环境分离。

服务端配置 `SEEDANCE_ATTESTOR`（签发平台及账户唯一标识）、`SEEDANCE_ATTESTATION_KEY`（独立密钥，至少 32 字节）、`SEEDANCE_MODEL_IDS`。本机与可信签发器通过服务端秘密配置持有同一验签密钥。管理命令和看板进程使用相同配置。网页无登记模型能力的写入接口。基础校验命令如下。

```sh
python3 -m intelligence.seedance_registry --db "$DB" import-receipt "$SIGNED_RECEIPT"
python3 -m intelligence.seedance_registry --db "$DB" status
```

文件外层包含 `receipt` 和小写十六进制 `hmac_sha256`。签名计算使用 HMAC-SHA256，输入为 `receipt` 的 UTF-8 JSON，序列化使用 `ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(',', ':')`。用于签名的原始回执保留在服务端数据库。

| 回执字段 | 来源和含义 |
| --- | --- |
| schema / family / status | 固定协议版本 `seedance-capability-receipt/1`、模型家族 `seedance`、实际任务结果 `succeeded` |
| issuer / task_id / model_id | 配置的平台账户、可核对的成功任务 ID、真实执行的模型 ID |
| observed_at / expires_at | 实测完成时间、签发方许可截止时间，均为 Unix 秒。另受服务端 `SEEDANCE_RECEIPT_MAX_AGE_DAYS` 约束，默认 30 天 |
| observed.mode | 实测模式 `text_to_video`、`image_to_video`、`multimodal`、`first_last_frame` 或 `extend` |
| observed.duration_ms / ratio / resolution | 该次实测可指定的单段请求时长、确切画幅和分辨率 |
| observed.native_audio | 该次实际成功使用的声音开关 |
| observed.max_shots | 该次实测片段能保持一致、可区分的镜头数，单镜头只填 1 |
| observed.references | 实际组合的数组，每项给出 `type` 和 `purpose`。同一种用途两个文件占两项，纯文生视频为空数组 |
| observed.chinese_speech / lip_sync | 可选布尔值。需要本次成功结果实际验证过中文发声、对口型才可签发；省略时改用画外音或后配 |

适配器每次读取、预检和导出时重新验证签名、档位配置和有效期。变更签发方配置、移出模型白名单、轮换密钥或过期会使对应组合停用。相互独立的能力记录以完整组合匹配，图生视频的尺寸与另一条多模态任务的参考素材不会拼成新能力。模型输出的切点、台词和字幕仍应在后期按审定时间轴核对；平台生成 API 未在本模块开放。

## 已获授权的实际文件

```sh
python3 -m intelligence.seedance_registry --db "$DB" register-asset "$SOURCE_FILE" --use subject --grant-source "$LICENSE_RECORD" --expires "$LICENSE_EXPIRES_ISO8601"
python3 -m intelligence.seedance_registry --db "$DB" revoke-asset "$ASSET_ID"
```

登记将真实图片、音视频复制到数据库同级的私有 `seedance-assets` 目录，通过 FFmpeg 实际解码（可通过 `INTEL_FFMPEG` 指定，本机图片也可使用 macOS 的 sips），记录实录可用帧时长、原文件名、文件类型、SHA-256、已许可用途、可查授权来源和可选有效期。`--use` 可重复。可选用途为 `subject`、`scene`、`prop`、`motion`、`voice`、`first_frame`、`last_frame` 、`screen_recording`、`music` 和 `sound_effect`。以个人肖像或人声制作前，授权记录应明确对应人、声音和目标用途。已登记的本地文件是制作素材，第三方平台上传及视频渲染属于后续平台操作。

复制或交接前重新读取文件并核对指纹和授权，导出包内列出文件名、素材 ID、类型、用途和引用镜头。首尾帧须绑定到对应生成片段的首尾镜头。需要展示真实软件操作的镜头须绑定覆盖该镜头时长的授权实录。模型参数、分段和后期音轨在三层提示词包中可核查。
