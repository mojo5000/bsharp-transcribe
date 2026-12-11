# Third-party notices

bsharp-transcribe's own code is licensed under the Apache License 2.0 ([LICENSE](LICENSE),
[NOTICE](NOTICE)). It does its work with other people's software, a pretrained model and,
behind the model, a dataset. None of them is in this repository: the install downloads each
from its upstream, under its own license. This file says what they are, who made them and
under which terms, so you can check they fit your use.

## The model

Transcription is done by [Transkun](https://github.com/Yujia-Yan/Transkun), by Yujia Yan and
Zhiyao Duan, under the MIT License. Its pretrained 2.0 checkpoint ships inside the
`transkun` package on PyPI, under the same license, and is downloaded with it. If you use
bsharp-transcribe in research, please cite Transkun's papers:

> Yujia Yan and Zhiyao Duan. Scoring intervals using non-hierarchical transformer for
> automatic piano transcription. In *Proc. International Society for Music Information
> Retrieval Conference (ISMIR)*, 2024. [arXiv:2404.09466](https://arxiv.org/abs/2404.09466)

> Yujia Yan, Frank Cwitkowitz and Zhiyao Duan. Skipping the frame-level: event-based piano
> transcription with neural semi-CRFs. In *Advances in Neural Information Processing Systems
> (NeurIPS)*, 2021. [OpenReview](https://openreview.net/forum?id=DGA8XbJ8FVd)

## The training data

Transkun's papers train and evaluate on the [MAESTRO](https://magenta.tensorflow.org/datasets/maestro)
dataset, and its training code reads MAESTRO; its README doesn't otherwise say what the
shipped checkpoint was trained on. MAESTRO is by Google's Magenta team and is licensed under
[Creative Commons Attribution-NonCommercial-ShareAlike 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)
(CC BY-NC-SA 4.0):

> Curtis Hawthorne, Andriy Stasyuk, Adam Roberts, Ian Simon, Cheng-Zhi Anna Huang, Sander
> Dieleman, Erich Elsen, Jesse Engel and Douglas Eck. Enabling factorized piano music
> modeling and generation with the MAESTRO dataset. In *International Conference on Learning
> Representations (ICLR)*, 2019.

The weights are released under MIT, but whether a dataset's non-commercial terms carry over
to a model trained on it is unsettled. If you plan commercial use, make your own judgement,
with advice if you need it. bsharp-transcribe neither ships nor modifies the weights.

## Libraries

The packages below are what `uv tool install` puts in bsharp-transcribe's environment at this
version, from `uv.lock`, with the license each declares. The direct dependencies come first;
the rest come in through them, mostly through Transkun and PyTorch. Some apply on one
platform only. `tests/test_third_party_notices.py` fails when `uv.lock` gains a runtime
package that isn't listed here.

Three things to know:

- **Copyleft, used as libraries.** soxr is LGPL-2.1-or-later, the wheels of soundfile and
  PyAV include LGPL builds of libsndfile and FFmpeg, and tqdm is partly MPL-2.0. They are
  installed unmodified, as separate libraries, and bsharp-transcribe redistributes none of
  them.
- **NVIDIA's CUDA libraries (Linux only).** PyTorch's Linux wheels depend on NVIDIA's
  `nvidia-*` and `cuda-toolkit` packages, which are proprietary and come under NVIDIA's own
  license agreements. They are not used on macOS or Windows.
- **Declared, not audited.** Each license is what the package states on PyPI. Read the
  package's own license file for the exact terms.

### Direct dependencies

| Package | License | Notes |
| --- | --- | --- |
| [transkun](https://github.com/Yujia-Yan/Transkun) | MIT | Includes the pretrained checkpoint; see above. |
| [av](https://github.com/PyAV-Org/PyAV) (PyAV) | BSD-3-Clause | Its wheels include FFmpeg libraries (LGPL). |
| [soundfile](https://github.com/bastibe/python-soundfile) | BSD-3-Clause | Its wheels include libsndfile (LGPL-2.1). |
| [soxr](https://github.com/dofuuz/python-soxr) | LGPL-2.1-or-later | |
| [click](https://github.com/pallets/click) | BSD-3-Clause | |
| [blockhead-clikit](https://github.com/mojo5000/blockhead-clikit) | MIT | |
| [setuptools](https://github.com/pypa/setuptools) | MIT | Pinned for Transkun's `pkg_resources` import. |

### Through the dependencies

| Package | License | Notes |
| --- | --- | --- |
| absl-py | Apache-2.0 | |
| cffi | MIT-0 | |
| colorama | BSD-3-Clause | Windows only. |
| contourpy | BSD-3-Clause | |
| cuda-bindings | Apache-2.0 | Linux only. |
| cuda-pathfinder | Apache-2.0 | Linux only. |
| cuda-toolkit | NVIDIA proprietary | Linux only. |
| cycler | BSD-3-Clause | |
| decorator | BSD-2-Clause | |
| filelock | MIT | |
| fonttools | MIT | |
| fsspec | BSD-3-Clause | |
| grpcio | Apache-2.0 | |
| importlib-resources | Apache-2.0 | |
| jinja2 | BSD-3-Clause | |
| kiwisolver | BSD-3-Clause | |
| markdown | BSD-3-Clause | |
| markdown-it-py | MIT | |
| markupsafe | BSD-3-Clause | |
| matplotlib | Matplotlib License (PSF-based) | |
| mdurl | MIT | |
| mido | MIT | |
| mir-eval | MIT | |
| moduleconf | MIT | |
| mpmath | BSD-3-Clause | |
| ncls | MIT | |
| networkx | BSD-3-Clause | |
| numpy | BSD-3-Clause | Bundled parts under 0BSD, MIT, Zlib and CC0-1.0. |
| nvidia-cublas | NVIDIA proprietary | Linux only. |
| nvidia-cuda-cupti | NVIDIA proprietary | Linux only. |
| nvidia-cuda-nvrtc | NVIDIA proprietary | Linux only. |
| nvidia-cuda-runtime | NVIDIA proprietary | Linux only. |
| nvidia-cudnn-cu13 | NVIDIA proprietary | Linux only. |
| nvidia-cufft | NVIDIA proprietary | Linux only. |
| nvidia-cufile | NVIDIA proprietary | Linux only. |
| nvidia-curand | NVIDIA proprietary | Linux only. |
| nvidia-cusolver | NVIDIA proprietary | Linux only. |
| nvidia-cusparse | NVIDIA proprietary | Linux only. |
| nvidia-cusparselt-cu13 | NVIDIA proprietary | Linux only. |
| nvidia-nccl-cu13 | NVIDIA proprietary | Linux only. |
| nvidia-nvjitlink | NVIDIA proprietary | Linux only. |
| nvidia-nvshmem-cu13 | NVIDIA proprietary | Linux only. |
| nvidia-nvtx | NVIDIA proprietary | Linux only. |
| packaging | Apache-2.0 OR BSD-2-Clause | |
| pandas | BSD-3-Clause | |
| pillow | MIT-CMU | |
| pretty-midi | MIT | |
| prompt-toolkit | BSD-3-Clause | |
| protobuf | BSD-3-Clause | |
| pycparser | BSD-3-Clause | |
| pydub | MIT | |
| pygments | BSD-2-Clause | |
| pyparsing | MIT | |
| python-dateutil | BSD-3-Clause | |
| pytorch-ranger | MIT | Its license field says "Apache"; its classifier says MIT. |
| questionary | MIT | |
| rich | MIT | |
| scipy | BSD-3-Clause | |
| seaborn | BSD-3-Clause | |
| six | MIT | |
| sox | BSD-3-Clause | |
| sympy | BSD-3-Clause | |
| tensorboard | Apache-2.0 | |
| tensorboard-data-server | Apache-2.0 | |
| torch | BSD-3-Clause | PyTorch. |
| torch-optimizer | Apache-2.0 | |
| torchaudio | BSD-2-Clause | |
| tqdm | MPL-2.0 AND MIT | |
| triton | MIT | Linux only. |
| typing-extensions | PSF-2.0 | |
| tzdata | Apache-2.0 | |
| wcwidth | MIT | |
| werkzeug | BSD-3-Clause | |
