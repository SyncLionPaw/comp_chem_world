# 新机器软件安装清单

对应 [HPC 配置](../configs/hpc.yaml)里的 50 个任务。**首测**表示给出一个优先安装的版本，兼容性仍需验证。

| 软件 | 安装版本或构建 | 对应 task |
| --- | --- | --- |
| Quantum ESPRESSO（QE） | **7.2**（MPI，含 `pw.x`、`ph.x`、`neb.x`）。采用仓库任务 170 指定的版本，作为 172 的可选引擎。[官方下载](https://github.com/QEF/q-e/releases/tag/qe-7.2) | 172（可选） |
| VASP | **6.4.1**，配授权 PAW 数据。101 指定此版，007、059、105、106 首测共用。106 新算需要支持普通 VTST NEB 的构建。 | 007、059、101、105、106 |
| ORCA | **6.0.1**，配套 MPI。两题均明确指定此版。 | 018、152 |
| CP2K | **2024.3**，与参考输出一致，配任务所需基组与赝势。 | 180 |
| GROMACS 普通版 | **2022.6**。069 有原生运行记录，088 首测共用。 | 069、088 |
| 恒 pH 版 GROMACS | **gromacs-constantph**（基于 GROMACS 2021），使用任务锁定的源码提交 `28807b1162cacd9dc797520bc509d12edca13d1a`。[源码仓库](https://gitlab.com/gromacs-constantph/constantph) | 217–221 |
| LAMMPS 经典 MD | **29Aug2024 update3** 首测，100 需支持 `rebomos` 与 `ilp/tmd`。034 的参考运行版本为 **2 Aug 2023 Update 4**，用同一新版前先核对粗粒化输入。 | 034、100 |
| LAMMPS + DeePMD | **LAMMPS 29Aug2024 update3 + DeePMD-kit 2.2.11（TensorFlow）** 首测。用各题原始模型检查插件与模型兼容性，181 还需四模型偏差输出。[DeePMD 发行版](https://github.com/deepmodeling/deepmd-kit/releases/tag/v2.2.11) | 045、046、181 |
| LAMMPS + ML-PACE | **LAMMPS 29Aug2024 update3 + PACE v.2023.11.25.fix + Calphy 2.1.2 + pyscal3 3.3.2**。启用 KOKKOS Serial、ML-PACE 和 EXTRA-FIX，确认 `lmp -h` 列出 `pace/kk` 和 `ti/spring`。[LAMMPS 源码包](https://codeload.github.com/lammps/lammps/tar.gz/refs/tags/stable_29Aug2024_update3) | 159 |
| AmberTools | **AmberTools 20** 优先，和参考解法记录的 Amber 20 路线一致。需要 `tleap`、`antechamber`、`parmchk2`、`sander` 及指定的 Amber 20 参数。之前推荐的 **24.8** 来自其他任务，只能作为备选首测版。 | 018 |
| OpenMM | **8.6.1** 首测。070 接受 OpenMM，该版本来自仓库其他任务的离线包。 | 070 |
| QC-IOData | **1.0.1**，任务构建直接检查此版本。 | 018 |
| PySCF + geomeTRIC | **PySCF 2.14.0** 四题共用，075 加 **geomeTRIC 1.1.1**。 | 075、147、148、166 |
| PACEMAKER / PyACE | **仓库随附的 PyACE 源码版（`66c35ea6e5`）+ ASE 3.23.0**，使用[对应源码包与补丁](../tasks/160-task160/environment/Dockerfile#L21)。安装后提供 `pacemaker` 和 `pace_yaml2yace`。 | 160 |
| SPaiNN + SHARC | **SPaiNN `461b414a` + SchNetPack 2.0.4 + PyTorch 2.6.0 + ASE 3.26.0**。165 另加带仓库补丁的 **SHARC 3.0 / PySHARC**。 | 164、165 |
| 沸石模型环境 | **Python 3.9.25 + SchNetPack 1.0.1 + PyTorch 1.13.1（CPU）+ ASE 3.22.1**。 | 194、196 |
| 金属势工具 | **ASE 3.29.0 + Calorine 4.0 + Phonopy 4.8.3**，为镜像的依赖版本。191 做缺陷分析，所用分析实现可自选。 | 186–188、191 |
| SOAP 工具 | **quippy-ase 0.10.3 + ASE 3.29.0 + NumPy 2.5.4 + SciPy 1.18.1**。 | 236、237 |
| Ai2-Kit | **1.1.0 + Python 3.12** 首测，训练后端随所选工作流固定。[版本发布页](https://pypi.org/project/ai2-kit/1.1.0/) | 185 |

| 其余 task | 软件说明 |
| --- | --- |
| 081 | Python 分析已有 CP2K 输出。 |
| 006、027、028、035、048、082、119、137、154、161 | 计算引擎按研究方案选，可复用上表。027 需要所选引擎支持开壳层 DFT、过渡态优化和频率分析。 |

**159 源码包校验**：上表链接下载的 LAMMPS 源码包为 142,300,137 字节，SHA-256 为 `75a9fb55d3c10f44cbc7b30313351ce9b12ab3003c1400147fa3590b6d651c73`，与任务锁定值一致。资产清单已改为指向该源码包。PACE 使用任务随附的 `lammps-user-pace-v.2023.11.25.fix.tar.gz`。[任务构建配置](../tasks/159-task159/environment/Dockerfile#L19)

**VASP 与 QE**：若暂时拿不到 VASP，可先安装 QE。007、059、101 和 105、106 的新算路线依赖 VASP 原生输出。用 QE 跑这些题需要适配输入、参考结果和 verifier。

普通 GROMACS 与恒 pH 版分开安装。SPaiNN 与沸石模型使用各自的 Python 环境。

这些题都在沙箱里跑。`hpc` 只是 `configs/hpc.yaml` 这份难题名单的名字。容器里多题共用的运行时收成家族镜像，题目 Dockerfile 直接 `FROM` 该镜像。没有单独安装步骤的题 `FROM comp-chem-world-base`。

| 家族镜像 | 任务 | 镜像里装的内容 |
| --- | --- | --- |
| `ccw/hpc-metals` | 186–188、191 | ASE 3.29.0、Calorine、Phonopy，`/opt/suite29-science` |
| `ccw/hpc-constantph` | 217–221 | gromacs-constantph `28807b1162`，`/opt/cphmd-reader` 与 `/opt/cphmd-analysis` |
| `ccw/hpc-soap` | 236、237 | quippy-ase 0.10.3 与上表 SOAP 依赖，`/opt/science` |
| `ccw/hpc-pyscf` | 147、148 | 两题相同的 PySCF lock，`/opt/organic-emitter-rate-constants` |
| `ccw/hpc-deepmd` | 045、046 | 两题相同的 DeePMD Python lock，`/opt/ccb-venv` |
| `ccw/hpc-spainn` | 164、165 | SPaiNN `461b414a`、SchNetPack 2.0.4、PyTorch 2.6.0、ASE 3.26.0，`/opt/case03-runtime` |
| `ccw/zeolite-nnp` | 194、196 | 上表沸石模型环境 |

075、166 的 PySCF lock 与 147 不同，181 不是 045 的同一套 pip 安装，165 的 SHARC 仍留在题目镜像里。这些不并进上面的家族。

版本依据：[任务说明、构建配置和参考文件](../tasks/) · [离线 wheel 清单](../shared/wheelhouse/manifest.json) · [资产清单](../shared/asset-store/manifest.json)
