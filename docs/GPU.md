# 可选 CUDA 搜索 / Optional CUDA search

## 在 Windows 上启用

使用 64 位 Python 3.12、支持 CUDA 12.4 的 NVIDIA 驱动及计算能力 7.5 或更高的 GPU。
在项目根目录运行以下命令。GPU 依赖文件已包含基础依赖。

```powershell
python -m pip install -r requirements-gpu.txt
python src/suit_table.py
python src/gpu_benchmark.py base --repeat 1
```

第二步在 `model/` 下生成向听和完成形查表。第三步只测试决策引擎，使用九组构造手牌。
它不会读屏或打开游戏，也不需要识牌模型。首次测量保存在 `live/verify/gpu_base.json`，
再次测试请运行 `python src/gpu_benchmark.py new`。在 `live/显卡策略对照.md` 查看同一批局面的结果。
单轮适合验证环境。需要比较延迟时，在首次测量中增加 `--repeat` 的值。

程序从当前 Python 环境和 CUDA 安装目录查找 NVRTC。
如已有 CUDA 12，可在启动前将 `RIICHI_CUDA_BIN` 设为含有
`nvrtc64_120_0.dll` 与配套 `nvrtc-builtins64_12*.dll` 的可信目录的绝对路径。
这种情况下可只安装 `requirements.txt`，仍需生成查表。
缺少 GPU 运行库、查表或可用显存时，应用会回退到 CPU 估值，基准脚本会报错。

上述安装让决策搜索用 GPU，识牌和文字识别用 CPU。已配好 ONNX Runtime CUDA
执行提供程序的环境也可加速识牌。CPU 版和 GPU 版 ONNX Runtime 使用相同的 Python
模块名，请在同一环境中只保留一个版本。启动参数 `--cpu` 可关闭两处加速。

## Windows setup

Use 64-bit Python 3.12, an NVIDIA driver compatible with CUDA 12.4 and a GPU with
compute capability 7.5 or higher. Run the three commands above from the repository
root. The GPU requirements include the base packages and the
[NVRTC 12.4.127 Windows wheel](https://pypi.org/project/nvidia-cuda-nvrtc-cu12/12.4.127/). The second command builds
the two lookup tables under `model/`.

The benchmark uses nine synthetic hands. It needs no model weights, screen
capture or game client. It preserves the first run in `live/verify/gpu_base.json`.
Run `python src/gpu_benchmark.py new` to compare the same hands and inspect
`live/显卡策略对照.md`. Use one round for a smoke test. For timing measurements,
increase `--repeat` when creating the baseline.

If CUDA 12 is already installed, you can install just `requirements.txt` and
build the lookup tables. To select an installation, set `RIICHI_CUDA_BIN` to the
absolute path of a trusted directory containing both NVRTC DLLs listed above.
The app falls back to CPU estimates if the runtime, tables or free GPU memory
are unavailable. The benchmark reports an error in these conditions.

The GPU requirements accelerate decision search and keep tile classification
and OCR on the CPU. Existing environments with a working ONNX Runtime CUDA
provider can also accelerate the tile classifier. Install only one ONNX Runtime
distribution per environment because the CPU and GPU wheels share a Python
module. Use `--cpu` to disable both accelerators.

## 识牌模型 / Tile classifier

```powershell
python tools/prepare_model.py
python tools/prepare_model.py --verify-only
```

首次运行下载并校验模型、配置、原始说明与许可证。第二条命令仅在本地校验。
The installer verifies the model, configuration, upstream README and license
against pinned SHA-256 digests before replacing local files. The second command
checks existing files offline.

- [ONNX export at revision d1da028](https://huggingface.co/xzhe121/mahjong_soul_vision-onnx/tree/d1da028b53b97e309e67ddfed6e4b61e85603f65)
- [Original classifier by pjura](https://huggingface.co/pjura/mahjong_soul_vision)
- [Model license, Apache 2.0](https://huggingface.co/xzhe121/mahjong_soul_vision-onnx/blob/d1da028b53b97e309e67ddfed6e4b61e85603f65/LICENSE)
