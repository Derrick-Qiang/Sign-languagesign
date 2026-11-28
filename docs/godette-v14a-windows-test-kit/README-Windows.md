# Godette v14A Windows 本地候选测试包

这是独立研究候选，不是已经部署的版本。2026-11-07 只读核对时，远端分支 `codex/godette-v14-reference-20261107` 仍在 `e8477dcd5c53495c0f555ae55fa8a1d97213f9a2`：已有 Blender 造型备份，但尚无本包中的 v14A GLB 和接入补丁。本包不依赖远端写入完成。

## 需要准备

- Windows、Git、Python 3.12（Python 3.10+ 是项目最低要求）。使用 PowerShell；以下不需要激活 venv 或更改执行策略。
- 可访问该私有 GitHub 仓库的现有账户。
- 你当前服务使用的原始动作 ZIP，以及包含 `corpus.sqlite3` 的原有完整语料目录。保留其已有 `.sha256` 校验文件。
- `dot-blender-handoff-20261106.zip` 只含交接素材，不能替代服务端动作 ZIP。缺少原动作包时，请停止在构建步骤，不要编造 catalog 或修改摘要绕过。

把本 ZIP 解压到一个全新目录，例如 `D:\SignBridge-v14A\godette-v14a-windows-test-kit`。另建的新仓库将放在它旁边。不要覆盖原项目、模型或 presentation。

## 1. 新建独立 checkout

以下均在 PowerShell 执行；路径示例请替换成自己的实际路径。每段成功后再继续。

```powershell
$kit = (Resolve-Path 'D:\SignBridge-v14A\godette-v14a-windows-test-kit').Path
Set-Location (Split-Path $kit)
git -c core.autocrlf=false clone --branch codex/godette-v14-reference-20261107 --single-branch https://github.com/betterway614/SignLanguage-Bridge.git SignLanguage-Bridge-v14A-test
if ($LASTEXITCODE -ne 0) { throw 'Clone failed' }
Set-Location .\SignLanguage-Bridge-v14A-test
git checkout --detach e8477dcd5c53495c0f555ae55fa8a1d97213f9a2
if ($LASTEXITCODE -ne 0) { throw 'Pinned checkout failed' }
git apply --check "$kit\minimal-integration.patch"
if ($LASTEXITCODE -ne 0) { throw 'Patch check failed; stop without changing the original project' }
git apply "$kit\minimal-integration.patch"
if ($LASTEXITCODE -ne 0) { throw 'Patch application failed' }
```

补丁只为新身份增加手动口型识别、独立 presentation 构建器、manifest/署名及测试，不修改原动作包、生成或语料。补丁可能提示一个末尾空行的非阻断 whitespace warning；不要手工修改模型摘要。

## 2. 检查模型并安装本地测试环境

```powershell
$avatar = Join-Path $kit 'assets\godette-reference-v14a.glb'
$actual = (Get-FileHash -Algorithm SHA256 -LiteralPath $avatar).Hash.ToLowerInvariant()
if ($actual -ne '535fc9ab96ec3d837e2568817abc41d593fac1c4fcad8565b45b29c5f4472f5e') { throw 'Wrong v14A model' }
py -3.12 -m venv .venv
if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 / venv unavailable' }
& .\.venv\Scripts\python.exe -m pip install -e '.[api,test]'
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
$env:ANIMATION_V14A_AVATAR_GLB = $avatar
& .\.venv\Scripts\python.exe -m pytest -q tests/test_v14a_presentation.py
if ($LASTEXITCODE -ne 0) { throw 'Presentation unit tests failed' }
```

构建器的单元测试使用受控测试 catalog，不等于下面真实原包已验收。Windows 用户不能创建符号链接时，相关测试会跳过；不要为了测试提升系统权限。

## 3. 用原有真实动作包构建全新 presentation

将下面两个路径换成你现有服务使用的真实路径：

```powershell
$archive = 'D:\YourExistingProject\data\original-motion-archive.zip'
$corpus = 'D:\YourExistingProject\data\full-corpus'
if (-not (Test-Path -LiteralPath $archive -PathType Leaf)) { throw 'Original motion archive not found' }
if (-not (Test-Path -LiteralPath (Join-Path $corpus 'corpus.sqlite3') -PathType Leaf)) { throw 'Corpus database not found' }
$presentation = Join-Path $PWD 'presentation-v14a-preview'
& .\.venv\Scripts\python.exe -c "from pathlib import Path; import sys; from slbridge.animation.registry import MotionRegistry; from slbridge.animation.godette_v14a_presentation import build_godette_v14a_presentation; p=Path(sys.argv[1]); s=Path(str(p)+'.sha256'); r=MotionRegistry(p,s.read_text(encoding='utf-8-sig').split()[0] if s.is_file() else None); build_godette_v14a_presentation(sys.argv[3],avatar=sys.argv[2],catalog=r.catalog()); print('v14A presentation created; research candidate only')" "$archive" "$avatar" "$presentation"
if ($LASTEXITCODE -ne 0) { throw 'Presentation build failed; do not bypass source or model checks' }
```

构建器拒绝已存在的输出目录，并核对六个 pilot 的源动作 SHA；保留 cap-0067 的 `source-quaternion-temporal-v1`。出现源摘要不匹配时，先确认原动作包版本，不要直接改 manifest 让它通过。已有输出需要重测时，改用另一个全新目录名。

## 4. 启动与检查

```powershell
& .\.venv\Scripts\python.exe -m slbridge.animation.cli --archive "$archive" --presentation "$presentation" --corpus "$corpus" --port 8874
```

打开 `http://127.0.0.1:8874/animation/`。若原服务还有识别模型，继续沿用原来的 `--catalog "原catalog路径" --model "原别名"` 参数。端口被原服务占用时，可改为 8875，并同步改变浏览器地址。

建议依次检查：
1. 新服装加载、原语料数量和检索仍在，不要把六个 pilot 当成全部语料。
2. 六个 pilot 的播放、暂停、拖动、倒退、结束保持与 Stop 复位。
3. cap-0067 在 4.08、4.12、4.16 秒附近的动作与原版本对照。
4. 手动嘴、眼、眉等控制及复位；上下牙、衣服和双手不应出现明显异常。
5. 浏览器控制台、终端是否有资源或校验错误。

关闭本测试终端即可停止。原部署和原 presentation 未被改动；回退时继续原启动命令即可。本包不合并分支、不上传、不部署。

## 口型与验收边界

- 精确 v14A 身份使用协调手动口型，小幅张嘴上限约 0.04 rad；无效控制骨骼时保持关闭。
- 自动口型仍关闭。不能把 v14A 冒充 v13 SHA，也不能复制旧自动嘴部校准强行开启。
- 已做 CPU 数值检查：六段 27,255 姿态、6,186,885 骨世界检查，无未驱动骨/下身默认姿态漂移；v13/v14A 20,394 对姿态骨矩阵一致；实际 GLB 口型 101 级检查；前端 focused tests 52 通过/1 跳过，构建器 12 通过。
- 未完成 Windows/浏览器 WebGL 真机验收、真实 MotionRegistry→CLI→服务器全流程验收、真人视频/手语语义验收、任意动作碰撞保证。上述项目需要本地实际检查，不能由 CPU 通过代替。
- 本包的补丁已在固定远端基线文件上应用验证，8 个结果文件摘要与已测候选完全相同。未在 Windows 执行这些说明。
- 本包含冻结 GLB、补丁、源文件结果摘要、复测证据 ZIP、署名；不包含原动作 ZIP、19,877 语料或 Python/Node 依赖。

来源：Godette (Rigged) by zahlenmaler，CC BY 4.0；请保留 `ATTRIBUTION.md`。原分支：https://github.com/betterway614/SignLanguage-Bridge/tree/codex/godette-v14-reference-20261107
