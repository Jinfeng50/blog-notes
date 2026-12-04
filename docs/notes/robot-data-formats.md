---
title: 机器人数据处理：从 rosbag 记录到训练样本
summary: 用一次遥控闭合夹爪的演示，算清一帧腕部图像、两维关节角和一条目标指令怎样组成训练样本，以及怎样从 LeRobot 或 RLDS 找回原始消息。
tags:
  - 机器人
  - ROS
  - 模仿学习
  - LeRobot
date: 2026-11-28
comments: true
---

# 机器人数据处理：从 rosbag 记录到训练样本

## 背景

操作员按下闭合夹爪的那一刻，训练样本里应该放哪一帧图像、哪组关节角、哪条动作指令？

腕部相机以 30 Hz 拍摄，关节状态以 100 Hz 上报，遥操作程序以 20 Hz 发指令。操作员把夹爪移到杯口两侧时，相机已经拍到了新画面，控制台却还在显示上一帧。如果把日志按时间排好，挑离指令最近的图像，模型就可能比操作员多看一帧。

## 结论

下次遇到抓空，回放腕部图像和夹爪指令，可以看出指令发出时杯子在哪儿。要复现操作员当时看到的画面，还得在录制时记下每条观测何时进入控制台的输入缓存。训练样本用这份记录选图。

从**采集**看，ROS 2 的 rosbag2 负责订阅和回放。从**存储**看，rosbag2 可以把同一批消息写进 MCAP，转换程序也可以把训练数值写成 Parquet。从**语义**看，LeRobotDataset 用一行表示一个训练步，RLDS 把这一步放进一个回合。这也解释了为什么一个 LeRobotDataset 里会同时出现 Parquet 和视频文件。步号和回合边界说明数据怎样配对，文件布局决定加载器去哪里找它们。[rosbag2 存储插件](https://github.com/ros2/rosbag2#storage-format-plugin-architecture) · [LeRobotDataset v2.1 实现](https://github.com/huggingface/lerobot/blob/v0.3.3/src/lerobot/datasets/lerobot_dataset.py) · [RLDS 数据模型](https://github.com/google-research/rlds#dataset-format)

## 过程

### 一、从腕部相机跟到断电前的最后一条记录

相机驱动往 `/wrist/image_raw` 发了一条消息。订阅者通过这个 topic 名找到图像流。它的消息类型是 `sensor_msgs/msg/Image`，它的 **schema** 定义了 `header`、高、宽、像素编码、行跨度和像素字节等字段。比如 `encoding="rgb8"` 表示每个像素按 RGB 顺序存三个 8 位分量，`step` 给出一行实际占用的字节数。从磁盘还原这些字段时，读取器还得知道整个 ROS 消息怎样序列化。本例 MCAP 的 ROS 2 profile 用 `cdr` 编码消息字节，用 `ros2msg` 或 `ros2idl` 描述 schema。解开 CDR 才能读到里面的 `rgb8`。[ROS 2 Image 消息定义](https://github.com/ros2/common_interfaces/blob/rolling/sensor_msgs/msg/Image.msg) · [MCAP 编码及 ROS 2 profile](https://mcap.dev/spec/registry#ros2)

相机的 `header.stamp` 按消息定义应是图像采集时间。本例假设驱动填入曝光时刻。`header.frame_id` 指相机光学坐标系，同一相机的许多张图都会用这个值。录制器另记自己的时间，表示它何时记录这条消息。MCAP 将其存为 `log_time`，另有 `publish_time` 表示发布时间，后者不可得时按规范填 `log_time`。这三种时间里，没有一项告诉我们控制台何时把这张图交给策略。拿包回实验室再回放，也只能测到回放时的延迟。[ROS 2 Image 消息定义](https://github.com/ros2/common_interfaces/blob/rolling/sensor_msgs/msg/Image.msg) · [MCAP Message 记录](https://mcap.dev/spec#message-op0x05)

在 ROS 1 现场，常用 `rosbag record` 把多个 topic 录进 ROS 1 的 `.bag` 文件，再用 `rosbag play` 重新发布。换到 ROS 2，录制、存储插件和回放由 rosbag2 框架衔接。下面这台机器装了 MCAP 插件，一次录制会生成含 `metadata.yaml` 和一个或多个 `.mcap` 文件的目录。另一个现场可以用 SQLite3 插件。MCAP 是有独立规范的文件格式，ROS 2 是它支持的一种消息环境。[ROS 1 rosbag 命令实现](https://github.com/ros/ros_comm/blob/noetic-devel/tools/rosbag/src/rosbag/rosbag_main.py) · [rosbag2 录制与回放](https://github.com/ros2/rosbag2) · [MCAP 存储插件](https://github.com/ros2/rosbag2/tree/rolling/rosbag2_storage_mcap)

```bash
ros2 bag record -s mcap -o cup-run /wrist/image_raw /joint_states \
  /gripper/target /gripper/feedback /teleop/input_trace /teleop/decision
# 在离线 ROS 环境回放
ros2 bag play cup-run
```

打开文件，一个 Channel 把 topic、消息编码和 schema ID 连起来。通用 MCAP 允许 channel 用 `schema_id=0` 表示无 schema，具体 profile 对编码另有约束。自定义夹爪消息也要核对写入器实际带上的类型定义。写入器可以把消息直接写在数据区，也可以先攒成 Chunk。启用分块时可选择块大小、块压缩算法（如 Zstd）及是否建消息索引、块索引。建了相应索引，读取器可按 topic 和记录时间定位到块，再解压命中的块。插件的 `fastwrite` 预设关闭分块，也省去了消息索引。[MCAP 文件规范](https://mcap.dev/spec) · [rosbag2 MCAP 写入选项与预设](https://github.com/ros2/rosbag2/tree/rolling/rosbag2_storage_mcap#writer-configuration)

假如录到一半突然断电，重启后先复制原文件，在副本上尝试恢复。已经持久化、边界完整、类型可识别的记录仍有机会读出。录制队列里尚未写出或只到操作系统易失缓存的像素可能已丢失。还有第三种情况，像素已经写全，文件尾用于定位它们的索引却来不及写。两种文件各有处理办法。

- 恢复 ROS 1 的 bag v2.0 时，可以运行 `rosbag reindex cup.bag.active`。Noetic 的实现从可读的文件头往后逐块扫描，必要时解压，根据连接和消息记录重建索引。碰到未结束或无法解析的块会停止，有可能截去坏尾。适合文件头和前面若干块仍然可读的录制。[rosbag reindex 命令](https://github.com/ros/ros_comm/blob/noetic-devel/tools/rosbag/src/rosbag/rosbag_main.py) · [bag v2.0 重建实现](https://github.com/ros/ros_comm/blob/noetic-devel/tools/rosbag/src/rosbag/bag.py)
- 对于 MCAP，可以用 `mcap recover damaged.mcap -o recovered.mcap` 顺序扫描，另写一份带新索引和摘要的文件。只有尾部索引缺失时，扫描仍可读到前面的消息。如果末条记录写了一半、压缩块无法解码，或消息引用的 Channel 已损坏，恢复的集合可能更小。按 topic 核对恢复出的条数、最后的消息 ID 和时间，再决定哪个回合可用于训练。[MCAP CLI 恢复说明](https://mcap.dev/guides/cli#recovering-data-from-a-corrupt-file)

### 二、训练器切出 16 步，磁盘读了多少？

先假定抓杯回合已经对齐成 64 个带动作的训练步，编号从 0 开始。训练器要取 `[20:36]`，也就是第 20 到 35 步的 state 和 action，图像只取第 20 步。以下布局都用同一批值，state 暂取肩、肘两个旋转关节，action 只取夹爪这一维。

**HDF5。** 已有演示可以用一个 Group 收拢一个回合，用 Dataset 放各自有形状和类型的数组。下面是这个项目约定的路径。如果 `state` 和 `action` 按行连续存放，读取的数值区间各自连续。如果启用分块压缩，读一个元素通常也要解压整个命中块。把图像存为每帧一块，取腕部图只需读这一帧的像素块。已有 HDF5 演示可以先查看 `dataset.chunks` 和 `dataset.compression`，再决定要不要重排。[HDF Group 的数据模型](https://support.hdfgroup.org/documentation/hdf5/latest/_h5_d_m__u_g.html) · [h5py 切片与分块存储](https://docs.h5py.org/en/stable/high/dataset.html#chunked-storage)

```python
import h5py

with h5py.File("cup.h5", "r") as f:
    ep = f["episodes/0"]
    state = ep["state"][20:36]   # (16, 2)，rad
    action = ep["action"][20:36] # (16, 1)，m
    wrist = ep["wrist"][20]      # (480, 640, 3)，uint8
```

**Zarr。** 假定冷缓存，state 的块形状为 `(16, 2)`，action 为 `(16, 1)`。`[20:36]` 跨过第 32 步，两个数组各读两块，共四个数值块。如果时间维块长改成 64，各读一块。在采用整块压缩的配置下，为了取 16 步，仍得解压 64 步。图像若按 `(1, 480, 640, 3)` 分块，读取起点帧另需一块。在对象存储上，小块能少传字节，也可能多发几次请求。以上数的是逻辑块，启用 sharding 后多个块可装进一个对象，缓存、范围读取和请求合并还会改变实际请求次数。[Zarr 分块与 sharding 指南](https://zarr.readthedocs.io/en/stable/user-guide/performance/)

**Parquet。** 让一行对应一步，state 和 action 各占一列，图像留在单独的视频里。假设每回合一个文件，按步号排序，每 32 行写一个行组。这次要读第 0、1 两个行组。在 PyArrow 中，假设 `pf` 是已打开的 `ParquetFile`，`pf.read_row_groups([0, 1], columns=["state", "action"]).slice(20, 16)` 会先取这两组的指定列，再切出 16 行。其他列可以跳过，这两列在示例里仍读了 64 行。若窗口完全落在一组里，只需选那一组。其他读取器还能否借统计信息、页索引少读字节，取决于文件和执行方式。[Parquet 文件布局](https://parquet.apache.org/docs/file-format/) · [PyArrow ParquetFile](https://arrow.apache.org/docs/python/generated/pyarrow.parquet.ParquetFile.html)

**单取视频的一帧。** 对帧间压缩的视频，播放器通常先找到目标之前可随机访问的关键帧，再往后解码。以 H.264 为例，假设每组画面（GOP）可以独立解码，组内没有 B 帧，第一组从第 0 帧开始。每 10 帧插入一个可独立解码的 IDR 帧，第 20 帧可从自身开始解码。若每 30 帧才有一个 IDR，第 20 帧便可能要从第 0 帧解起。连续读一批相邻窗口可以复用已解码的帧，乱序抽一帧的成本则更受关键帧间隔和缓存影响。[FFmpeg 输入定位与精确 seek](https://ffmpeg.org/ffmpeg.html)

## 细节

### 三、第 20 步闭合夹爪，究竟选哪条消息？

回到操作员按键的那一刻。本例把控制台锁定给操作员的那一帧，作为策略在这一步能看到的画面。这里只训练夹爪这一维，动作定义为**两指间的绝对目标开度，单位 m**。关节状态按 `JointState.name` 取 `shoulder`、`elbow` 对应的 `position`，两者都是旋转关节，单位 rad。[ROS 2 JointState 定义](https://github.com/ros2/common_interfaces/blob/rolling/sensor_msgs/msg/JointState.msg)

以下时间、数值、编号和回合长度都是**示意值**。假设相机硬件钟、关节控制器和主机时钟已映射到同一时间轴，本例忽略剩余误差。录制器在回合开始前已启动，各模态已有初始观测。以回合开始为 0 ms，决策周期 50 ms，第 20 步在 **1000 ms** 冻结观测，对应的指令在 **1002 ms** 发出。

先给控制台的输入缓存加一条诊断记录。每当一条观测更新为可读状态，就在同一把锁内记下消息标识和当前时间，随后发到 `/teleop/input_trace`。本例每个观测 topic 只有一个发布者，源时间戳在该流内唯一，因此用“topic 加源时间戳”标识原消息。冻结快照时再记下截止时刻和步号，通过 `/teleop/decision` 关联随后发出的指令 ID。录制器订阅这两个诊断 topic，写盘再晚也能查到事件发生时刻。

| 消息 ID | 消息内容 | 采集或发出时刻（ms） | 到达策略输入端（ms） |
| --- | --- | ---: | ---: |
| I29 | 腕部图，杯口在两指之间 | 964.667 | 977 |
| J99 | 肩、肘角度 `[0.30, -0.42]` rad | 987 | 990 |
| J100 | 肩、肘角度 `[0.31, -0.40]` rad | 997 | 999 |
| I30 | 下一张腕部图，杯沿更靠近指尖 | 998 | 1006 |
| A20 | 夹爪绝对目标开度 `0.012` m | 1002（发出） | —（输出指令） |
| G1 | 夹爪实测开度 `0.026` m | 1030 | 1033 |

转换时，把本回合的初始缓存也算进去。对每个观测 topic，筛掉采集时刻或输入端到达时刻晚于截止点的消息，再从剩下的消息里选采集时刻最新的一条。这也正是示例控制台更新缓存的规则。某一模态没有合格记录，就把这一步标成缺观测，跳过以它为起点的训练样本。指令由决策日志里的 ID 配对。

1. 图像选 **I29**。它在 977 ms 到达。I30 虽在 998 ms 曝光，到 1006 ms 才可读。按曝光时间到指令的距离选，I30 只差 4 ms，I29 差 37.333 ms，恰好会选中控制台当时还看不到的画面。
2. 关节选 **J100**。两条状态都赶上了截止点，997 ms 采集的那条更新，所以 `state = [0.31, -0.40]` rad。往后借一条状态来插值，也会用到当时尚未收到的测量。
3. 动作选 **A20**。在第 20 步的观测上，操作员要求合到 12 mm，即 `action = [0.012]` m。G1 是稍后传感器量到的 26 mm。如果拿 `0.026` 当标签，模型学的是“发令 28 ms 后夹爪有多宽”，执行延迟与接触杯壁的影响都会混进标签。

怎么从样本找回相机原图？本项目的转换器另存一份溯源表，键为 `(回合 ID, 步号)`。`(cup-000, 20)` 这一行指向 `I29 / J100 / A20`。转换器用诊断记录里的标识匹配原消息，再给每条消息登记原文件的 SHA-256、topic 和该 topic 内从 0 起算的文件顺序号。表里的 I29 等短名是为了方便阅读。例如 I29 对应本次原文件的 `/wrist/image_raw` 第 29 号消息，J100 对应 `/joint_states` 第 100 号，A20 对应 `/gripper/target` 第 20 号。离线读原文件时按相同文件顺序枚举该 topic，命中后再用表中的源时间复核。

在安装了 ROS 2 和 Python 包 `mcap` 的环境中，下面几行就能取回 I29。文件名从溯源表查出，`log_time_order=False` 让读取顺序与登记顺序一致。[MCAP Python 读取接口](https://mcap.dev/docs/python/mcap-apidoc/mcap.reader#mcap.reader.McapReader.iter_messages)

```python
from itertools import islice
from mcap.reader import make_reader
from rclpy.serialization import deserialize_message
from sensor_msgs.msg import Image

with open("cup-run/cup-run_0.mcap", "rb") as f:
    stream = make_reader(f).iter_messages(topics=["/wrist/image_raw"], log_time_order=False)
    _, _, msg = next(islice(stream, 29, None))
    image = deserialize_message(msg.data, Image)
    print(image.header.stamp, image.encoding, image.height, image.width)
```

把打印出的源时间换算到回合时钟，应得到 964.667 ms。第 20 步的视频帧只留 I29 的画面。单看这一帧，查不到 I30 曾在 998 ms 曝光、在 1006 ms 才到达。若视频用有损编码，连 I29 的原始像素值也得回 MCAP 里找。

### 四、同一条样本，交给 LeRobot 或 RLDS

**LeRobotDataset 格式 v2.1。** 以下按 Hugging Face LeRobot 的源码标签 `v0.3.3` 写，源码中的格式常量为 `v2.1`。示例用每回合单独存视频的模式，`cup-000` 是数据集第一个回合。相关目录如下。[格式版本与读写器](https://github.com/huggingface/lerobot/blob/v0.3.3/src/lerobot/datasets/lerobot_dataset.py) · [v2.1 路径模板与默认字段](https://github.com/huggingface/lerobot/blob/v0.3.3/src/lerobot/datasets/utils.py)

```text
cup-dataset/
├── meta/
│   ├── info.json
│   ├── tasks.jsonl
│   ├── episodes.jsonl
│   └── episodes_stats.jsonl
├── data/chunk-000/episode_000000.parquet
└── videos/chunk-000/observation.images.wrist/episode_000000.mp4
```

`info.json` 给出 `codebase_version="v2.1"`、`fps=20`、数据和视频路径模板及 `features`。本项目定义 `observation.state` 为 float32、形状 `[2]`，维名依次为 `shoulder_rad`、`elbow_rad`。`action` 为 float32、形状 `[1]`，维名为 `gripper_target_m`。`observation.images.wrist` 的类型是 `video`，形状 `[480, 640, 3]`，维名为 `height, width, channels`。关节顺序、开度含义和相机名都由抓杯项目约定。格式提供的是特征描述方式和默认索引字段。[特征定义与 Arrow 类型映射](https://github.com/huggingface/lerobot/blob/v0.3.3/src/lerobot/datasets/utils.py)

下面是 Parquet 中第 20 号行。前五个键是该版本的默认字段。`index` 在数据集内计数，`frame_index` 在回合内计数，两者在首个回合恰好相等。本例让 `timestamp` 取训练步时刻，单位 s，因而 `20 / 20 = 1.0`。该实现把单维数值特征 `shape=(1,)` 映射为标量列，表里的 `0.012` 对应动作向量的唯一分量。[默认字段与列类型](https://github.com/huggingface/lerobot/blob/v0.3.3/src/lerobot/datasets/utils.py) · [步号、时间与全局索引的生成](https://github.com/huggingface/lerobot/blob/v0.3.3/src/lerobot/datasets/lerobot_dataset.py)

```json
{"episode_index": 0, "frame_index": 20, "index": 20, "timestamp": 1.0, "task_index": 0, "observation.state": [0.31, -0.40], "action": 0.012}
```

Parquet 里没有腕部图像列。转换器按训练步把选中的图逐帧写成 20 fps 视频，第 20 号视频帧取自 I29。读取器按回合号和视频特征名找到上面的 MP4，再按行里的 `timestamp=1.0` s 解码。若把 30 Hz 原片直接放过去，在 1.0 s 定位到的画面就未必是 I29。`tasks.jsonl` 中的 `{"task_index":0,"task":"抓起杯子"}` 给出任务文字。`episodes.jsonl` 中的 `{"episode_index":0,"tasks":["抓起杯子"],"length":64}` 界定这个回合的 0 至 63 步，因此 `[20:36]` 全在同一回合内。`episodes_stats.jsonl` 存逐回合统计。原始消息 ID 和输入到达时间由项目的溯源表保存。[LeRobotDataset 回合元数据与视频查询](https://github.com/huggingface/lerobot/blob/v0.3.3/src/lerobot/datasets/lerobot_dataset.py)

**RLDS。** 转换器可以消费同一批已对齐的记录，按回合写出有序的 steps。下面是交给 TFDS builder 的 Python 结构片段，`rgb_I29` 表示从 I29 解出的 RGB 数组。`steps` 的首尾在示例中省略。加载后的一个 episode 含有一个由 step 组成的 `tf.data.Dataset`。[RLDS episode 与 step 定义](https://github.com/google-research/rlds#dataset-format)

```python
episode = {
    "episode_id": "cup-000",
    "task": "抓起杯子",
    "steps": [
        # ... 步 0 至 19 ...
        {
            "step_index": 20,
            "observation": {"wrist": rgb_I29, "state": [0.31, -0.40]},
            "action": [0.012],
            "is_first": False,
            "is_last": False,
            "is_terminal": False,
        },
        # ... 其余动作步和最后一次观测 ...
    ],
}
```

这里 `observation` 表示决策前可见的图像与关节角（rad），`action` 是基于这次观测发出的目标开度（m）。`step_index`、任务文字和观测内部的键是项目约定，`(episode_id, step_index)` 仍能查到那三条消息。RLDS 要求 step 有 `is_first` 和 `is_last`，可选字段 `is_terminal` 表达环境终止。本例假设已录到成功提杯后的最终观测，转换器写出 64 个有效动作步，随后追加第 64 号观测步。步 0 的 `is_first=True`，步 64 的 `is_last=True, is_terminal=True`。末步保持相同字段结构，其 action 占位值无效，训练时屏蔽。如果是操作员提前掐断录制，末步可用 `is_last=True, is_terminal=False` 表示截断。[RLDS 边界与末步字段语义](https://github.com/google-research/rlds#dataset-format)

无论交给哪个加载器，选 I29、配 A20 的工作都在转换程序写出训练步之前完成。RLDS 约定 episode/step 的语义，TensorFlow Datasets（TFDS）负责按 builder 定义生成并加载数据集，TFRecord 是它可用的一种磁盘记录格式。Open X-Embodiment 把多来源机器人数据整理成 RLDS 回合供训练和评估，具体机器人的动作维度和单位仍要查各数据集的定义。[TFDS 文件格式](https://www.tensorflow.org/datasets/api_docs/python/tfds/core/FileFormat) · [Open X-Embodiment 数据说明](https://github.com/google-deepmind/open_x_embodiment#dataset-structure) · [Open X-Embodiment 原始论文](https://arxiv.org/abs/2310.08864)

## 复盘

| 要解决的问题 | 本例的选择 | 验收时实际读一次什么 |
| --- | --- | --- |
| 现场故障回放 | 按现场 ROS 版本录包，本例用 rosbag2 写 MCAP | 回放故障前后的图像、目标和反馈，并核对输入端诊断消息 |
| 复用已有 HDF5 演示 | 沿用回合 Group 和数组 Dataset，核对轴、单位及 chunk 形状 | 切出 16 步数值和一帧图，检查是否跨回合 |
| 从对象存储批量读训练窗口 | 密集数组可用 Zarr，按窗口调时间块和 shard。只取表格中的少数列时可用 Parquet 并按回合、步号排布 | 用真实的随机起点和批大小测请求数、传输字节与解码时间 |
| 向 LeRobot 或 RLDS 管线交付 | 按接收端版本生成 LeRobot 表格、视频及元数据，或用 builder 生成 RLDS episodes | 从第 20 步反查 I29、J100、A20，再检查末步能否参与动作训练 |

一个月后改成 10 Hz，先找回同一份 30 Hz 原图、100 Hz 关节流、全部 20 Hz 指令和夹爪反馈，包括当时没被第 20 步选中的 I30。还要能读到输入可用时刻、决策快照、指令 ID、回合起止和最终观测。随录制留存原文件校验和、schema、标定、各时钟的域和同步映射（含漂移、误差及重启分段）。随转换版本留存关节顺序和单位、动作是绝对目标还是增量、观测截止规则、缺帧处理、视频编码参数以及训练步到原消息的映射。

例如保持回合零点不动，10 Hz 取 0、100、200 ms 等决策点，沿用“该决策发出的绝对目标”作标签。新的第 10 步仍落在 1000 ms，复算应再次得到 I29、J100 和 A20，目标仍是 12 mm。100 ms 内可能还有另一条 20 Hz 指令。若改为学习这段时间里的整串动作，就要把两条指令按发出顺序编码，另记这套动作定义。验收时从 10 Hz 数据集读第 10 步，顺着溯源表打开原图。它应当还是那张在 964.667 ms 曝光、977 ms 到达控制台的杯口照片。

## 参考

- 相机字段和断电恢复见 [ROS 2 Image](https://github.com/ros2/common_interfaces/blob/rolling/sensor_msgs/msg/Image.msg) · [MCAP 规范](https://mcap.dev/spec) · [MCAP CLI](https://mcap.dev/guides/cli)
- 查训练窗口涉及的存储布局可参阅 [HDF5 数据模型](https://support.hdfgroup.org/documentation/hdf5/latest/_h5_d_m__u_g.html) · [Zarr 性能指南](https://zarr.readthedocs.io/en/stable/user-guide/performance/) · [Parquet 文件布局](https://parquet.apache.org/docs/file-format/)
- 数据集字段与边界见 [LeRobot v0.3.3 源码](https://github.com/huggingface/lerobot/tree/v0.3.3/src/lerobot/datasets) · [RLDS](https://github.com/google-research/rlds#dataset-format) · [Open X-Embodiment 论文](https://arxiv.org/abs/2310.08864)
