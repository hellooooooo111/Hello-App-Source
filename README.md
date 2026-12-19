# Hello-App-Source

[在 iPad 上添加到 AltLoad](https://hellooooooo111.github.io/Hello-App-Source/)

适用于 AltLoad 2.2.0 和 2.3.0。请订阅 main 分支的 [source.json](https://raw.githubusercontent.com/hellooooooo111/Hello-App-Source/refs/heads/main/source.json) 原始 HTTPS 地址。应用源只提供发布信息和下载链接。签名及安装在设备上进行。

| 应用 | 上游 | 核验依据 |
| --- | --- | --- |
| 植物大战僵尸杂交版 iOS | [GitHub Releases](https://github.com/Dey410/PvZ-Hybrid-For-iOS/releases/latest) | 稳定版标签、唯一匹配的 iOS 资产、构建号、大小和 GitHub SHA256 |
| 看剧 AI | [开发者下载目录](https://kanju.ai/v1/app-downloads) | 仅接受网站自签渠道的指定 CDN 路径。网站版本标签与包内版本可能不同，以包内两项版本为准。网站未提供独立包签名，每次下载后计算 SHA256，拒绝同地址替换 |

GitHub Actions 每 6 小时在 UTC 00、06、12、18 时的第 17 分钟排队检查，也可手动触发 Update apps。上游无新版本时不提交。因限流无法读取 GitHub API 时使用同仓库的最新发布页和资产摘要。下载和静态验证均在临时目录中进行，不执行 IPA，不上传或转存 IPA。每个源独立处理，任一失败会使工作流标红并保留该应用上次通过验证的版本。

[AltLoad 读取规则](https://github.com/mirazbakis/AltLoad/blob/v2.2.0/docs/SOURCES.md) 支持数字分段比较与签名团队后缀。打开客户端或下拉刷新后可查看更新，系统授权和安装需在设备端完成。静态校验不能证明应用安全、签名可用或存档兼容。升级前请先备份。

## 维护

看剧 AI 主目录可能拒绝 GitHub 运行器的请求。此时尝试应用内列出的两个备用域名，仅在两条 iOS 记录相同时采用。若运行器仍收到 403，另一个独立检查任务可使用相同校验程序验证发布并提交两份 JSON。仓库变量 `KANJU_VERIFIED` 仅包含最近一次成功检查的 Unix 秒数及文件 SHA256。仅当记录不超过 6 小时且匹配现存摘要时，工作流会给出警告并沿用该验证结果。此记录不能批准新版本，过期或不匹配将报告失败。

使用 Python 3.11 以上版本，无第三方运行依赖。运行 `python3 sync.py` 验证索引，`python3 -m unittest -v` 执行独立测试，`python3 sync.py --update` 获取上游版本。仅更新指定应用可加 `--only` 和原始 Bundle ID。

新增应用时先核验发布者和稳定下载入口，在 sync.py 的 CATALOG 明确登记原始标识、发布仓库和资产名规则。GitHub 规则的两个捕获组分别是版本与构建号。首次通过 advance 和 save 写入验证记录，补充正反测试后提交。无可验证来源、同版本重打包、降低构建号、包标识改变或不支持的二进制格式均需人工复核。releases.json 保存版本、构建号和摘要，source.json 由它生成。

仓库只允许提交程序、测试、说明、两份 JSON 及工作流。不要提交 IPA、设备数据、个人凭据或签名材料。
