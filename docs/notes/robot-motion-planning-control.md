---
title: 机械臂运动规划与控制：MoveJ、MoveL、MoveP 与轨迹生成
summary: 夹爪要原路退出夹具，胶嘴却要绕过示教点。用二连杆算清 MoveJ 和 MoveL 的路径、关节速度和限位，再看过弯、避障、轨迹跟踪与 VLA 动作怎样接起来。
tags:
  - 机器人
  - 运动规划
  - 运动控制
  - 运动学
date: 2026-12-14
comments: true
---

# 机械臂运动规划与控制：MoveJ、MoveL、MoveP 与轨迹生成

夹爪从工件正上方竖直下降 40 mm，闭合，准备抬起来。下降前的六个关节角都记下来了，直接 `robot.movej(q_above)` 回去，能保证工件从夹具里原路退出吗？

再看同一台机械臂。它把工件放到另一副夹具上，换成胶枪，沿工件边缘涂胶。程序里存了好几个拐点。如果每个点都走得很准，到了点再发下一条指令，拐角处反倒容易积胶。

**这是一个六自由度机械臂的教学工位，文中没有真机运行记录。** 假定取件槽只允许竖直进出，胶路的几个角允许倒圆，另有一段圆弧要按图纸走。先把程序写成伪代码，省略异常处理和工艺信号的具体时序。

```python
robot.movej(q_above)                 # 从初始姿态到取件上方
robot.movel(pick)
close_and_check_grasp()
robot.movel(above)                   # 沿槽退出
carry_and_place(part, fixture)       # 带着工件绕过挡块，放稳再松手
change_tool_and_check_tcp()
approach_and_start_dispensing()
robot.movep(w1, v=0.20, r=0.005)
robot.movep(w2, v=0.20, r=0.005)
robot.movep(arc_start, v=0.20, r=0)
robot.movec(via, arc_end, v=0.20)
finish_dispensing_and_retract()
robot.movej(q_home)
```

`above` 是 `q_above` 对应的夹爪位姿。在两条路径都可行时，MoveJ 和 MoveL 都能把夹爪送回工件上方，槽壁却限制了它在中途能往旁边偏多少。

胶枪这几行也有个问题。圆弧起点写了 `r=0`，胶阀开着的时候能这样接吗？

## 从一次 movej 调用看起

[上一篇逆运动学文章](/notes/robot-ik-nullspace-qp)讨论了给定末端位姿，怎样找到关节解。拿到 `q_above`，还看不出肘部从哪里扫过去、哪个关节要先减速。至于手臂有没有跟上，还得看反馈。

![目标经过路径生成、运动学检查、定时和插补到控制器，传感器将实际运动反馈给控制器](/media/robot-motion-planning-control/assets/motion-pipeline.svg)

图中实线表示一种可能的实现。上位机只调了一次函数，后面的规划可以在机器人控制柜里完成，也可以由上位机先算好整段轨迹。虚线表示即使用户程序不再发目标，伺服仍在读取反馈。[Modern Robotics 第 11.1 节][m4]

| 工位上要回答的问题 | 输入和输出 |
| --- | --- |
| 先取件还是先换胶枪？ | 任务规划（Task Planning）根据工件、工具和任务状态安排技能顺序及失败后的处理 |
| 怎样把工件送到另一副夹具？ | 运动规划（Motion Planning）从当前状态、目标、环境和运动约束出发，寻找可行运动 |
| 中间经过哪里？ | 路径规划（Path Planning）给出一条几何路径。若在工具空间指定路径，逆运动学（Inverse Kinematics，IK）负责寻找相应的关节配置 |
| 什么时候走到哪里？ | 轨迹规划（Trajectory Planning）生成随时间变化的参考。如果几何路径已经确定，沿路径安排进度就叫时间参数化（Time Parameterization） |
| 这一个周期该给什么？ | 插值（Interpolation）规定节点之间的取值。在数控和机器人语境里，按节拍算出各轴中间指令常称为插补 |
| 这一周期少走了一点怎么办？ | 反馈控制（Feedback Control）用实测状态修正输出。位置、速度等目标的闭环跟踪是伺服控制（Servo Control）的典型任务 |

这里把运动规划拆开讲，实际求解可以交错进行。给 MoveJ 一个末端目标，可以先解终点 IK 再连关节路径。要求胶嘴走直线，则要沿线检查 IK。也有方法直接在时间上优化整段运动。只看函数名，推不出控制柜里用了哪种求解器。

## 回到同一个点，夹爪走的是哪条路

### MoveJ 同步的是关节

关节空间（Joint Space）里，一个点记录整台机械臂的配置。把六个旋转关节的角度排成 $q\in\mathbb R^6$，内部统一用 rad，先把跨圈和限位处理好。令 $s$ 从 0 增到 1，最简单的同步方法是让每个轴走完相同比例的行程。

$$
\begin{aligned}
\Delta q&=q_{\rm goal}-q_{\rm start},\\
q(s)&=q_{\rm start}+s\Delta q,\\
T(s)&=\operatorname{FK}(q(s)).
\end{aligned}
$$

正运动学（Forward Kinematics，FK）把关节角换成工具相对基座的位姿 $T$。一个轴要转 90°，另一个只转 30°。当 $s=0.5$，它们分别转了 45° 和 15°。共用进度时，两个轴同时到，第一个轴的角速度是第二个轴的三倍。反过来，只要求同时到，并不能推出中途也按这个比例走。

[Universal Robots（UR）的 PolyScope SW 5.21][pol]描述了 MoveJ 的关节同步到达。[同版本 URScript 的 `movej`][urj]允许传关节位置，也允许传位姿，由控制器做 IK。传位姿时，应先弄清控制器选的关节解和预想的是否一致。这里用一个 $s$ 协调各轴，方便计算。固定关节解和角度展开方式，这条直线在无障碍的欧氏关节空间里最短。换成 TCP 路程、避障或最短用时，结论都得重新算。

### MoveL 约束的是哪个点

笛卡尔空间（Cartesian Space）里，先选好工具中心点（Tool Center Point，TCP）。夹爪可以取两指之间的抓取中心，胶枪可以取喷嘴尖端。MoveL 的直线要求落在这个点上，腕部、法兰、两根手指各有自己的路径。

沿用[手眼标定](/notes/robot-hand-eye-calibration)里的记号，${}^BT_S$ 把工具系 $S$ 中的齐次坐标变到基座系 $B$。给工件建一个用户坐标系（User Frame）$U$，则 ${}^BT_S={}^BT_U\,{}^UT_S$。程序说“往上 40 mm”，到底沿哪个系的 z 轴？世界系（World）可以按车间竖直方向定义，机器人基座（Base）可能倾斜，工具系（Tool）的 z 轴甚至正朝下。固定坐标系间的刚体变换保持直线，换个系直接照抄同一组增量，方向却可能反了。

这里让基座 z 轴朝上，取件时夹爪朝向不变。把两个 TCP 位置都变到基座系，记为 $p_0,p_1$，单位 m。直线上的位置为

$$
p(s)=(1-s)p_0+sp_1,\qquad 0\le s\le1.
$$

若还需转动工具，可以把平移和旋转分开插值。令 $R_0,R_1\in SO(3)$ 把工具系向量转到基座系。一种选择是

$$
R(s)=R_0\exp\!\left(s\log(R_0^\mathsf T R_1)\right).
$$

先求相对旋转，矩阵对数给出轴角对应的反对称矩阵，再按进度转过相应角度，右乘回起始朝向。取最短转动分支时，也可以用单位四元数球面线性插值（Spherical Linear Interpolation，SLERP）。要处理四元数正负号，恰好相差 180° 时还要选方向。$s$ 匀速变化才对应匀角速度。[教材的分离插值][m10]、[SciPy Slerp][sl]和 [Pilz 的 LIN 实现][pilz]可对照阅读。

直接对欧拉角逐项取平均，偏航从 179° 到 −179° 会经过 0°，转了 358°。即使先展开角度，多轴旋转还有顺序和参数奇异的问题。回到夹具，令 $R_1=R_0$，这段插值就保持了夹爪朝向。

### 把两条路径算出来

沿用上一篇的平面二连杆。第一杆相对基座 x 轴逆时针转 $q_1$，第二杆相对第一杆转 $q_2$。两杆各长 1 m。这里只有两个自由度，**只要求二维位置，不额外指定末端朝向**。

$$
\begin{aligned}
x&=l_1\cos q_1+l_2\cos(q_1+q_2),\\
y&=l_1\sin q_1+l_2\sin(q_1+q_2).
\end{aligned}
$$

起始关节角 $(0°,90°)$，终止关节角 $(90°,90°)$。代进去，末端从 $A=(1,1)$ m 走到 $B=(-1,1)$ m。

![二连杆从右侧 A 到左侧 B，深色连杆为中点配置，浅色为其他采样时刻](/media/robot-motion-planning-control/assets/movej-vs-movel.svg)

左图的 MoveJ 只转肩，肘角一直是 90°。把两根杆想成一把不变形的直角尺，尺子绕基座转了四分之一圈。末端离基座始终是 $\sqrt 2$ m，走出的弧长是 $\pi/\sqrt 2$ m。关节角里的一次函数经过 FK 的正弦和余弦，到了末端就成了圆弧。

右图的 MoveL 要求 $x=1-2s$、$y=1$，坐标数值以 m 计。走到中点 $(0,1)$，两杆必须再折一些。用余弦定理求肘角，在整段上选 $q_2>0$ 这一支。以下代码可以单独运行。

```python
import numpy as np

s = np.linspace(0, 1, 2001)
x, y = 1 - 2*s, np.ones_like(s)          # m
l1 = l2 = 1.0
c = (x*x + y*y - l1*l1 - l2*l2)/(2*l1*l2)
assert np.all(np.abs(c) <= 1 + 1e-12)
q2 = np.arccos(np.clip(c, -1, 1))
q1 = np.arctan2(y, x) - np.arctan2(l2*np.sin(q2), l1+l2*np.cos(q2))
print(np.rad2deg([q1[1000], q2[1000]]))  # [30. 120.]
```

先判可达再用 `clip` 吸收舍入误差，否则超出工作空间的目标也会被夹到边界上。六轴机械臂沿线求 IK 时，可以用前一解作初值，逐点检查关节跳变、位姿残差和限位。热启动有助于保持分支连续，不能保证整条路径可解。

| 2001 个采样点 | MoveJ | MoveL |
| --- | ---: | ---: |
| 中点关节角 | (45°, 90°) | (30°, 120°) |
| 中点 TCP 位置（m） | (0, 1.414214) | (0, 1) |
| 累加相邻 TCP 点距离（m） | 2.221441 | 2.000000 |
| 到目标线段的最大距离（m） | 0.414214 | 小于 $10^{-12}$ |

现在只加一条限制，肘角允许范围为 $[0°,110°]$。起点、终点、MoveJ 全程都满足。MoveL 到中点要 120°，另一支要 −120°，两支都超限。即便把速度降到原来的十分之一，中点还是走不到。要么换工件相对基座的位置，要么在工艺允许时改路径。实际工位还可能碰到不可达区域、分支断开、碰撞，或有位置解却无法产生所需方向速度的奇异位形。

## 同一条路径，可以花多长时间走完

前面用的 $s$ 是无量纲路径参数，既不表示秒，也不一定和弧长成正比。路径（Path）$q=q(s)$ 规定从哪里走。给定时刻 $t$（s）对应的进度 $s(t)$，才得到轨迹（Trajectory）。对光滑段用链式法则，

$$
\begin{aligned}
q(t)&=q(s(t)),\\
\dot q&=q'(s)\dot s,\\
\ddot q&=q''(s)\dot s^2+q'(s)\ddot s.
\end{aligned}
$$

撇号对 $s$ 求导，点对时间求导。$\dot s$ 的单位为 $\mathrm{s}^{-1}$，$\ddot s$ 为 $\mathrm{s}^{-2}$，关节速度和加速度分别为 rad/s、rad/s²。同一条路径把执行时间拉长一倍，保持进度曲线的形状，速度减半，加速度变为四分之一。即使进度匀速，弯曲的关节路径上第一项也可以不为零。[Modern Robotics 第 9 章][m10]

先让两组计算共用 $s=t/(2\,\mathrm{s})$，花 2 s 走完。两端速度非零，只比较运动段内的关系。动画按半速播放，图上标的是算例时间。

![共用进度的二连杆运动，观察右侧肘部先收后展](/media/robot-motion-planning-control/assets/two-link.gif)

MoveL 的 TCP 一直向左走，速度为 $(-1,0)$ m/s。肩关节一开始却不用转。起步时第二杆竖直，肘关节以 1 rad/s 转动，正好能让末端以 1 m/s 向左走。到中点，改由肩关节以 1 rad/s 转动，肘关节瞬时静止。

![同一进度下的 TCP 路径、关节路径以及两个关节的速度，圆点标出中点](/media/robot-motion-planning-control/assets/joint-vs-cartesian.svg)

用上一篇的 Jacobian（雅可比矩阵）也能验证。三维任务沿用基座系表达的几何速度，先线速度后角速度，

$$
v=\begin{bmatrix}\dot p\\\omega\end{bmatrix}=J(q)\dot q.
$$

$\dot p$ 是 TCP 原点的速度（m/s），$\omega$ 是角速度（rad/s）。本例只用二维位置的两行，$J$ 单位 m/rad。因为 $J$ 随关节配置变化，给它同一个末端速度，反解出的关节速度也会变。本例还可以直接对 IK 求导。令 $L=1$ m，$X=x/L$。由于 $y=L$，有 $\cos q_2=(X^2-1)/2$。两杆等长，第一杆的方向等于目标方位角减去一半肘角。对所选分支，

$$
\dot q_2=-\frac{X\dot X}{\sin q_2},\qquad
\dot q_1=-\frac{\dot X}{1+X^2}-\frac{\dot q_2}{2}.
$$

代入 $\dot X=-1\,\mathrm{s}^{-1}$，角速度以 rad/s 计。

| 时刻（s） | MoveJ 的 $(\dot q_1,\dot q_2)$（rad/s） | MoveL 的 $(\dot q_1,\dot q_2)$（rad/s） |
| ---: | ---: | ---: |
| 0 | (0.7854, 0) | (0, 1) |
| 1 | (0.7854, 0) | (1, 0) |
| 2 | (0.7854, 0) | (1, −1) |

只看这三行还会漏掉一个峰值。MoveL 的肩关节在后半段达到约 1.0862 rad/s。假如该轴上限是 1 rad/s，把整段匀速运动从 2 s 延长到 2.2 s，峰值就降到约 0.9874 rad/s。限速可以这样处理，肘角超限却不行。

计算和作图文件见<a href="/media/robot-motion-planning-control/numerical-example.py" download="numerical-example.py">数值脚本</a>、[采样表](/media/robot-motion-planning-control/results.csv)、[验证记录](/media/robot-motion-planning-control/verification.json)和<a href="/media/robot-motion-planning-control/generate-figures.py" download="generate-figures.py">绘图脚本</a>。在装好 NumPy 的 Python 3 环境运行 `python3 numerical-example.py`。脚本用 FK 复算整条直线，用差分核对解析速度，并对照圆弧的精确长度。再装 Matplotlib、Pillow 和 Noto Sans CJK 字体，运行 `python3 generate-figures.py` 可以重画本文的图。

## 胶嘴为什么要绕过示教点

假定出胶流量稳定在 400 mm³/s，胶嘴相对工件以 200 mm/s 前进。忽略胶的拉伸、铺展和阀门延迟，每走 1 mm 分到 2 mm³ 胶。拐角降到 100 mm/s，同样长的一段就分到 4 mm³。若停着等下一条指令，胶还在往外出。喷涂时，移动速度同样影响一个位置暴露在喷幅下的时间。

### MoveP 和连续写几行 MoveL 有什么区别

先查 UR SW 5.21 的定义。[URScript][urp]把 `movep(pose, a=1.2, v=0.25, r=0)` 称为 **Move Process**。这种工艺运动（Process Motion）让工具加速到指定速率，沿直线走，在段间用圆弧过渡。`a` 是工具加速度（m/s²），`v` 是工具速率（m/s），`r` 是过渡半径（m）。`pose` 也可以写成关节位置，此时通过 FK 得到目标位姿。读代码时只看那六个数，容易把它误认成 MoveJ。

[示教器上的 MoveP][pol]面向涂胶、点胶等场合，默认各路点（Waypoint）共享过渡半径。换到脚本，`movep` 的 `r` 默认值是 0。要复现示教器上的转角，先对一下每个路点实际用了多大的半径。

![左图两段直线精确到 W，中图绕过 W，右图显式圆弧经过 V](/media/robot-motion-planning-control/assets/motion-primitives.svg)

左图两段 MoveL 都要求直线，且在 W 精确停下（Exact Stop）。下一段从静止起步。若控制器提前拿到了下一段，且允许在 W 附近改变路径，MoveL 也能做过渡（Corner Blending）。[UR 的 Blend Trajectories][bt]说明 MoveL 之间在笛卡尔空间平滑衔接，可能在进入过渡前减速。

中图的 MoveP 沿圆弧匀速过渡，姿态在两段之间平滑插值。这里的匀速指速率，速度向量的方向一直在变。首尾要加减速，工艺段能否维持目标速度也得看机器人能力。遇到接近 180° 的掉头，半径可能小到无法匀速过弯。手册列出的结果包括运行时异常。

还有一条容易写反的规则。这个版本允许从 MoveJ 或 MoveL 过渡进 MoveP，反向从 MoveP 接回 MoveJ 或 MoveL 时，MoveP 末点按停止点处理。连续出胶期间也不能在路点阻塞等待输入信号或操作员确认。[过渡方向][bt]、[工艺等待限制][pol]

### MoveC 的经过点和过渡半径

右图从 A 出发，经 V 到 B。三个不共线的位置确定圆，经过点还选定从 A 到 B 走哪段弧。点挤得很近或近乎共线时，位置误差会明显影响拟合出的圆。图中的 V 是胶路的一部分，中图的 W 则是两条原始直线的交点，允许绕过去。

在 UR 的 [`movec(pose_via, pose_to, a, v, r, mode)`][urc] 中，起点取当前位姿，`pose_via` 只用位置。`mode=0` 从起始朝向插到目标朝向。`mode=1` 的 Fixed 保持工具**相对圆弧切线**的朝向，此时 `pose_to` 也只用位置。沿四分之一圆走，切线转过 90°，Fixed 并不保证工具在基座系下保持原朝向。`r` 控制终点附近的过渡，圆弧本身的半径由三点决定。PolyScope 对应的 CircleMove 从 MoveP 节点添加。[示教器操作][pol]

下表只按运动形式归类。各家的姿态模式和过渡参数不能直接互换。

| 所查资料 | 关节或点到点运动 | 直线 | 圆弧 | 能确认的范围 |
| --- | --- | --- | --- | --- |
| [UR SW 5.21][pol] | MoveJ | MoveL | MoveCircle | MoveP 是这里讨论的工艺运动 |
| [ABB RAPID，RobotWare 6.16.04][abb] | `MoveJ` | `MoveL` | `MoveC` | `zonedata` 区分停止点和飞越点，`fine` 是预定义停止点 |
| [KUKA.PLC mxAutomation][kuka] | `KRC_MoveDirectAbsolute` | `KRC_MoveLinearAbsolute` | `KRC_MoveCircAbsolute` | 只列官网的绝对目标功能块，页面未标小版本 |

点到点（Point-to-Point，PTP）描述从一处到另一处的运动要求。把 PTP、任意多点序列都写成 MoveP，读者就没法根据手册判断胶嘴到 W 会不会停。

## 拐角处到底能走多快

沿 x 轴正向以 $v$ 进入 W，沿 y 轴正向以同样速率离开。若严格贴着两段直线，速度要从 $(v,0)$ 变为 $(0,v)$。只要 $v>0$，速度变化量的模就是 $\sqrt2v$。用零时间完成这样的变化需要无界加速度。所以想精确走这个尖角，速度就得降到零。连续路径（Continuous Path）要非零速通过，需要给转向留出一段路。

把直角两边各截掉 $r$，补一段相切的四分之一圆。圆心到 W 的距离是 $\sqrt2r$，圆弧离 W 最近的点仍相距 $(\sqrt2-1)r$。取 $r=20$ mm，最近也差 8.28 mm。这里算的是**示教点到新路径的最短距离**，不要拿它代替整条胶路的轮廓公差。

![5 mm 和 20 mm 圆角与原折线对比，右侧放大显示 W 到大圆弧的距离](/media/robot-motion-planning-control/assets/blend-radius.svg)

圆弧上法向加速度负责改变方向。令 $r$ 为实际圆弧半径（m），$v$ 为速率（m/s），若可用法向加速度最多是 $a_{n,\max}$（m/s²），则

$$
a_n=\frac{v^2}{r},\qquad v_{\max}=\sqrt{a_{n,\max}r}.
$$

假定 $a_{n,\max}=2$ m/s²。取 5 mm 半径，以 0.20 m/s 过弯需要 8 m/s²，只按这一项算也得降到 0.10 m/s。换成 20 mm 半径才刚好允许 0.20 m/s。若工艺又要求胶嘴离 W 不超过 3 mm，大圆角先在几何上就不合格。可以缩小半径、降低工艺速度并相应调整出胶量。

上图是理想相切圆弧模型。实际 Blend Radius 要按接口解释，不能把任意控制器上的设置值直接当作轨迹各处的曲率半径。[UR Blend Parameters][bp]还列出了进出速度、运动时间和指令类型等因素。相邻过渡区不能重叠，短边两头都设大半径尤其要检查。

直线和圆弧相切，几何上切向连续，若两边速率也相同，速度就连续了。但曲率从 0 跳到 $1/r$，法向加速度仍会突变。切向还可能要加减速，关节本身也有限制。要限制加加速度（jerk，加速度对时间的导数），还得处理曲率怎样变化以及沿路怎样调速。如果只在几个采样点上检查加速度大小，就会漏掉段间的跳变。

## 设了 200 mm/s，为什么只跑到 126 mm/s

先回到夹爪下降的 40 mm。若从头到尾匀速 200 mm/s，只要 0.2 s。这个估算把起步前和停下后的速度都忽略了。假定起终速度为零，直线长度 $D>0$（m），速度上限 $V>0$（m/s），加减速大小相同，均为 $A>0$（m/s²）。暂不限制 jerk。

从静止加到 $V$ 要 $t_a=V/A$ 秒。加速段平均速度 $V/2$，距离 $d_a=V^2/(2A)$。刹车还要留出同样长的一段。若 $D\ge V^2/A$，速度图是梯形，匀速段距离 $d_c$ 和总时间 $T$ 为

$$
\begin{aligned}
d_c&=D-\frac{V^2}{A},\\
T&=2t_a+\frac{d_c}{V}=\frac D V+\frac V A.
\end{aligned}
$$

恰好相等时只有一个瞬间达到 $V$。再短些，前半程加速，后半程减速，速度图退化为三角形。把两段距离相加有 $D=v_{\rm peak}^2/A$，所以

$$
v_{\rm peak}=\sqrt{AD},\qquad T=2\sqrt{D/A}.
$$

| 行程（mm） | 速度上限（mm/s） | 加速度上限（mm/s²） | 峰值（mm/s） | 总时间（s） |
| ---: | ---: | ---: | ---: | ---: |
| 300 | 200 | 400 | 200 | 2.000 |
| 40 | 200 | 400 | 126.49 | 0.632 |
| 300 | 400 | 400 | 346.41 | 1.732 |
| 300 | 200 | 800 | 200 | 1.750 |
| 100 | 200 | 400 | 200 | 1.000 |

第一行加速 0.5 s 走 50 mm，中间 200 mm 匀速走 1 s。第二行连一次完整加速都放不下。第三行把速度设置翻倍，只省下约 0.27 s。实际抓取还要等夹爪闭合确认，这部分时间表里没算。

![40 mm 三角形与 300 mm 梯形、七段 S 曲线，横轴为秒](/media/robot-motion-planning-control/assets/velocity-profiles.svg)

梯形的加速度从 0 跳到 $A$，切换瞬间没有有限的普通 jerk 值。绿线给加速度留出变化时间。以 1.6 m/s³ 的 jerk 用 0.25 s 把加速度从 0 提到 0.4 m/s²，保持 0.25 s，再用 0.25 s 降回零。加速度图下的面积为 0.20 m/s。接着匀速 0.75 s，再对称减速，300 mm 共用 2.25 s。这是一个七段限 jerk 的 S 曲线例子，短行程可以没有恒加速度段或匀速段。

### 五次多项式也很平滑，能直接拿来限速吗

固定在同一条 300 mm 直线上，都给 2.25 s。令 $u=t/T$，位置 $x=Ds(u)$。三次多项式在两端指定位置和零速度，五次再指定两端加速度为零，解系数得到

$$
\begin{aligned}
s_3(u)&=3u^2-2u^3,\\
s_5(u)&=10u^3-15u^4+6u^5.
\end{aligned}
$$

对 $u$ 求一、二、三阶导数，再分别乘 $D/T$、$D/T^2$、$D/T^3$，就是速度、加速度和 jerk。图中只画运动段内的导数，三次曲线接静止段时的加速度跳变没有画成有限尖峰。

![同一直线同一时长，三次、五次和分段限 jerk 曲线的位移、速度、加速度、jerk](/media/robot-motion-planning-control/assets/trajectory-derivatives.svg)

右上角的五次曲线在中点达到 $1.875D/T=0.25$ m/s，已经超过前面定的 0.20 m/s。要沿用这个五次函数，仅按速度要求就得给它至少 2.8125 s。端点加速度为零，无法保证中间不超速。分段恒定 jerk 则允许 jerk 在切换时跳变，加速度仍连续。[时间缩放方法][m11]

多关节共用进度时，把直线关节模型代回导数公式。对每个有行程的轴，若对称速度和加速度上限分别为 $V_i$（rad/s）、$A_i$（rad/s²），有

$$
\begin{aligned}
0&\le\dot s\le\min_i\frac{V_i}{|\Delta q_i|},\\
|\ddot s|&\le\min_i\frac{A_i}{|\Delta q_i|}.
\end{aligned}
$$

不动的轴跳过。决定进度上限的轴，可能和决定加速度上限的轴不同。若还限关节 jerk（rad/s³），同样要检查三阶导数。对于 MoveL，$q'(s)$ 随位置改变，$q''(s)\dot s^2$ 还占用一部分加速度余量，某处必须慢下来，就得在到达那里之前开始减速。[沿路径考虑动力学限制][m12]

## 工件要绕过挡块，谁来找路

再来看开头略过的 `carry_and_place`。工件离开取件槽以后，目标夹具在挡块另一侧。直接 MoveL 会撞，改用 MoveJ，末端也许正好从上方绕开了。能不能就这样搬？

![左侧直接插值导致 TCP 或连杆碰撞，右侧对关节空间采样路径简化、平滑后再用 FK 绘制](/media/robot-motion-planning-control/assets/collision-planning.svg)

图里仍用二连杆，撤掉刚才的 110° 限制。在桌面俯视图上放一个圆心为 $(0.50,1.14)$ m、半径 0.18 m 的挡块，两杆简化成线段。左图橙色直线穿过挡块。再看深色的第二杆，那个时刻末端离挡块还有一段距离，杆身却穿进去了。只拿 TCP 轨迹检查，连这一帧都判不对。

工作空间（Workspace）里画的是挡块、连杆和工具。换到配置空间（Configuration Space），一组 $q$ 是一个点。把每组会碰撞的配置涂黑，挡块就变成配置空间里的禁区。碰撞检测（Collision Checking）要检查各连杆、工具、附着工件和环境，还要检查不允许相交的机器人部件之间的自碰撞（Self Collision）。搬运途中若要求托盘始终水平，还要把朝向写成路径约束（Path Constraints），只给终点朝向不够。[配置空间障碍][m1]、[MoveIt 的规划请求][planning]

右图是用 Python 做的一次小型概率路图（Probabilistic Roadmap，PRM）计算。在肩角 −20° 到 100°、肘角 50° 到 150° 的范围内随机撒点，去掉碰撞和余量不足的点，尝试连接近邻。两端都合格还要沿边检查。最后在图上按关节空间距离找一条路。灰点是选中的路图节点经 FK 得到的 TCP 位置。先尝试跨过多余节点，再在关节空间削去折角，得到绿色路径。[PRM 构造][m2]

这个例子固定随机种子 42。按每轴每步不超过 0.005 rad 离散检查两根杆到圆心的距离，再减去半径。规划所得折线的最小采样间隙约 60.0 mm，平滑后只剩 56.4 mm。拐角圆滑了一些，离挡块也近了约 3.6 mm。接下来要给新路径分配时间，复查关节速度、加速度和实际插补得到的路径。离散采样可能漏掉两点之间的碰撞，真实工位还有连杆厚度、工件尺寸和标定误差。[OMPL 的状态与边检查][valid]

只想为当前搬运找一条路，也可以从起点长出一棵快速探索随机树（Rapidly-exploring Random Tree，RRT），反复向采样目标扩展。[RRT-Connect][rrt]从两端长树，并尝试让另一棵树连续向新节点靠拢。[RRT*][optimal]还会比较候选父节点的代价、重新连接邻居。在论文假设下，样本不断增加时解的代价趋向最优。给它有限的规划时间，不能保证拿到最短路。一次搜索超时也不能证明无路可走。[树的扩展过程][m3]

### 在 MoveIt 2 里怎样接起来

![一条可配置的 MoveIt 2 规划执行链，从模型与状态到规划插件、后处理和硬件接口](/media/robot-motion-planning-control/assets/software-stack.svg)

以 [MoveIt 2 Rolling 的 `move_group`][move] 为例。ROS 2（Robot Operating System 2）提供节点、话题、服务和动作等通信机制。应用发出规划请求，`move_group` 汇集机器人模型、当前关节状态和场景，调用配置的规划插件。规划成功后，若请求执行，才通过相应的控制器接口提交轨迹。[ROS 2 基本概念][ros]、[Planning Pipeline][pipeline]

- 统一机器人描述格式（URDF，Unified Robot Description Format）给出关节、连杆和碰撞几何等信息。语义机器人描述格式（SRDF，Semantic Robot Description Format）补充规划组等语义。MoveIt 的 RobotState 能按模型更新各连杆变换，PlanningScene 管理场景和碰撞查询。工件夹稳后要把它附着到工具上，放稳后再更新为场景物体。
- IK 可以交给运动学插件。例如 [Orocos Kinematics and Dynamics Library（KDL）插件][kin]封装串联机构的数值 IK。单独写控制程序也可以用 Pinocchio 做运动学和[递归牛顿欧拉逆动力学][pin]。并不需要把两个库串起来求一次 IK。
- Open Motion Planning Library（OMPL）提供[采样规划器][om]。在这个组合里，MoveIt 把具体机器人的状态空间、有效性检查等交给规划器使用。换一套模型、漏掉桌面或没有更新夹爪开度，规划器解的就是另一个问题。
- 若要求的运动形式很明确，可以选 [Pilz Industrial Motion Planner][pilz]。文档中的 PTP 用同步关节梯形速度，耗时最长的轴带其他轴同步。LIN 用位置直线和姿态 SLERP，CIRC 按圆弧生成位置。该版本的 LIN、CIRC 要求起始速度为零，输出关节轨迹。指定了 LIN，遇到挡块也不能擅自绕弯。

### 胶路已经定好，手柄目标却一直在变

假定胶路已经验过轮廓，现在想把涂胶时间缩短半秒。换到遥操作，操作员刚推了一下手柄，手臂还没停，又给了一个新目标。这两个问题都要算时间，已知条件差得很远。

对胶路，沿哪儿走已经确定。[TOPP-RA][topp]（Time-Optimal Path Parameterization via Reachability Analysis）把路径离散，在约束下从终点往回算各处还能顺利到达终点的速度范围，再向前选取可行的控制量。典型变量是 $\dot s^2$ 和 $\ddot s$。它求固定路径在所建约束下的时间参数化，能用哪些约束要看具体建模与离散方式。[toppra 文档][ta]

MoveIt 的 [Time-Optimal Trajectory Generation（TOTG）][time]会拟合路径段，再采样新的路点。结果可能在容差内偏离输入路径。像前面贴着挡块绕过去的那一段，就要重新检查间隙。[Trajectory Processing][proc]也注明该实现要求起终静止。已经含时间信息的工业轨迹，重新定时后还要核对工艺速度。

对于手柄的新目标，可以把当前和目标的关节位置、速度、加速度，以及速度、加速度和 jerk 限制交给 [Ruckig][ruckig]。这种在线轨迹生成（Online Trajectory Generation，OTG）可以从非零速度起步。查看 [v0.15.3 的 `update`][code]，输入改变时会重新计算，再按时间步取下一个状态。实际跟踪滞后时，要区分预测的下一状态和测到的状态。

[Ruckig 原论文][otg]研究的时间最优性有相应的状态和约束假设。直接给两个关节状态，没有指定胶嘴中间必须沿哪条线走。在 MoveIt 里还可以把 Ruckig 用作已有轨迹的限 jerk 平滑步骤，[官方配置示例][time]把它放在时间参数化之后。这里输入的是一整条轨迹。

## 从参考轨迹到编码器反馈

假设上位机提交的轨迹里，肩关节在 0.5 s 和 0.6 s 各有一个路点。控制器运行到 0.54 s，该取哪个角度？如果两个点分别是 0.20 rad 和 0.30 rad，线性插值得到 0.24 rad。

换一种插值方法，结果可能就变了。[ROS 2 Jazzy 的 Joint Trajectory Controller（JTC）][traj]在 `spline` 模式下，只给位置用线性插值，只保证位置连续。给位置和速度用三次，速度连续。再给加速度用五次，加速度也连续。给各点都填零速度，插出来的曲线就会在每个点速度归零。“没有填速度”和“填了一列零速度”，执行效果会很不一样。

在一种常见配置里，MoveIt 通过 `FollowJointTrajectory` 动作把带时间的关节目标交给 JTC。[ros2_control][control] 的 Controller Manager 周期性读取硬件状态、更新控制器、写回命令。每个周期按轨迹时间得到期望的 $q_d,\dot q_d,\ddot q_d$，编码器提供实际位置 $q$，速度 $\dot q$ 可由驱动器估计。跟踪误差（Tracking Error）取 $e=q_d-q$。比较前先把两边对齐到同一时刻。

![单关节一阶滞后模型的参考角度、模拟反馈和两者之差，非实测数据](/media/robot-motion-planning-control/assets/trajectory-tracking.svg)

左图是一段 2 s 转过 1 rad 的五次参考。为了看清右图的误差，故意用一阶模型 $\dot q=(q_d-q)/\tau_f$ 模拟反馈，时间常数 $\tau_f=0.08$ s，初值 0，用 0.001 s 步长前向欧拉积分。最大误差约 0.0741 rad。运动快的地方，两条位置曲线看上去还很接近，单独画误差就看清楚了。这里的时间常数和步长都是作图参数。

### 控制器给出去的是角度、速度还是力矩

位置接口给目标角，速度接口给目标角速度，力矩接口给关节力矩。一个典型的电机驱动结构是外层位置环根据位置误差给出速度要求，速度环据此算力矩或电流要求，内层电流环调节电机电流。[ODrive 的级联控制示例][loop]可以看到切换输入模式后哪些环仍在工作。工业机械臂也可能把这些环分散到控制柜和各轴驱动器。

[JTC 的接口说明][jtc]里可以看到控制分工。使用 `position` 命令接口时，期望位置直接转发给关节。选相应的 `velocity` 或单独的 `effort` 接口并配置增益时，可以把跟踪误差通过比例、积分、微分（Proportional–Integral–Derivative，PID）控制映射成命令。不能看到驱动上游跑着 JTC，就说所有关节位置环都在这台上位机里。

看抬升动作更容易理解前馈。夹爪夹住了工件，即使停在空中，肩关节通常也得出力。固定基座、刚性连杆、旋转关节，先忽略摩擦和外部接触，把抓牢的工件算进负载模型，动力学写成

$$
M(q)\ddot q+C(q,\dot q)\dot q+g(q)=\tau.
$$

$M$ 是惯性矩阵，同样的关节加速度，手臂伸出去和收回来所需力矩不同。$C\dot q$ 包含科氏和离心项，运动中的关节会互相影响。$g$ 是平衡重力所需的力矩。三项和右边的关节驱动力矩 $\tau$ 单位都是 N·m。给定位形、速度和加速度反求力矩，就是逆动力学。[动力学方程][m8]、[逆动力学][m9]

假定接口接收总关节力矩，可以先估计执行参考运动需要的力矩，再用误差修正。举一个简化的关节空间控制律，

$$
\begin{aligned}
\tau_{\rm ff}&=\widehat M(q_d)\ddot q_d+
\widehat C(q_d,\dot q_d)\dot q_d+\widehat g(q_d),\\
\tau_{\rm cmd}&=\tau_{\rm ff}+K_p e+K_d(\dot q_d-\dot q)\\
&\quad+K_i\int_0^t e(\xi)\,\mathrm d\xi .
\end{aligned}
$$

帽子表示模型估计。第一行是前馈，参考加速时不用等到落后才出力。第二行依次用当前误差、速度误差和累积误差修正。取对角增益，$K_p$、$K_d$、$K_i$ 的单位分别为 N·m/rad、N·m·s/rad、N·m/(rad·s)。实际还要处理力矩饱和、积分累积和测量噪声。负载估错，重力补偿也会跟着错。这里直接在力矩上相加，和把误差修正放在惯性矩阵里面的计算力矩法要分开看。[PID][m5]、[模型前馈与反馈][m7]

若放件时已经碰到支撑面，目标还往下移，继续追位置可能把接触力推高。阻抗控制可以让位移、速度偏差产生类似弹簧和阻尼的作用力。导纳控制则可用测得的外力经虚拟动力学得到运动修正，再交给位置或速度控制器。要按接触方向、传感器坐标系和闭环稳定性设计。[控制目标][m4]、[ros2_control 导纳控制器][adm]

## 遥操作每来一帧，都发一次 MoveJ 吗

操作员把手柄往左推了一小段，随即松手。若程序把每一帧位置都当成一次独立的点到点运动，控制器排队执行时，人已经松手，机械臂还在走旧目标。若新请求会打断旧请求，频繁重启加减速也可能产生顿挫。究竟是排队、抢占还是拒绝，要查正在用的软件开发工具包（SDK）和控制模式。

下面把“用户要不要逐周期发”和“控制器内部有没有实时循环”分开。表中周期要求指调用侧。除单独注明的两行，其余均按 URScript SW 5.21。

| 接口 | 输入、空间和约束 | 谁生成运动 | 目标更新与周期 | 用途和限制 |
| --- | --- | --- | --- | --- |
| [MoveJ][urj] | 关节角或位姿，关节空间协调到达 | 控制器规划关节运动 | 按段给，不逐周期发 | 空行程。TCP 可走弯路 |
| [MoveL][url] | 位姿或经 FK 转换的关节角，TCP 直线 | 控制器生成直线运动 | 按段给，不逐周期发 | 接近、拔出。整段要有连续解 |
| [MoveP][urp] | 工具目标、速度、过渡半径 | 控制器生成工艺段及过渡 | 连续段需及时可用，无需逐周期发 | 涂胶。过渡可偏离路点 |
| [MoveC][urc] | 经过点、终点和姿态模式 | 控制器生成 TCP 圆弧 | 按弧段给，不逐周期发 | 圆弧轮廓。经过点朝向不参与 |
| [ServoJ][urs] | 关节位置参考，指定作用时间 | 外层提供参考流，控制器跟踪 | 建议每时间步更新，依赖节拍 | 在线跟随。噪声和更新过慢会影响稳定性 |
| [`ur_rtde` 1.6.6 的 `servoL`][rtde] | 工具空间目标位姿 | 外层更新位姿，库提供伺服接口 | 连续跟随需按时更新 | 笛卡尔遥操作。该版 `speed`、`acceleration` 未使用 |
| [SpeedJ][sj] | 各关节速度和主轴加速度 | 控制器加速到指定关节速度 | 改速时更新，恒值无需逐周期重发 | 点动。没有终点位置 |
| [SpeedL][ssl] | 工具线速度、角速度和加速度参数 | 控制器生成速度过渡 | 随需求更新，应用要管时效 | 连续跟随。要另管停止和关节约束 |
| [SW 5.23 `direct_torque`][torque] | 六轴力矩（N·m） | 调用方计算控制量，控制器补偿重力 | 每个机器人时间步调用，500 Hz | 自定义力矩控制。不能重复补重力 |

这几页手册放在一起，最容易误读的是参数 `t`。它有时是整段的运动时间，有时只决定函数多久返回。

- [`movej`][urj] 和 [`movel`][url] 指定运动时间时，时间优先于速度、加速度设置。前者的 `v` 和 `a` 针对主导关节轴，单位 rad/s、rad/s²，后者针对工具，单位 m/s、m/s²。
- [`servoj`][urs] 的 `t` 是这次控制的作用时间，函数在此期间阻塞，该版本默认 0.002 s。增益过高或前瞻时间过短，配上低频、带噪声的目标容易振动。表里的 `servoL` 是另一个库的接口，其文档也说明按 `time` 阻塞，不能把这个名字直接当成 URScript 内置函数。
- [`speedj`][sj]、[`speedl`][ssl] 指定 `t` 后到时返回，即使还没达到要求的速度。不指定则达到目标速度时返回。**函数返回不表示速度归零。**
- [`direct_torque`][torque] 漏掉时间步会退回位置控制，后续运动或停止仍要显式处理。该版本始终补偿重力，默认还补偿摩擦。前面算出的总力矩不能原样送入这个接口。

遥操作时，操作员不断根据画面修正目标。可以让接收端给目标打时间戳，伺服线程按自己的周期取有效参考，限制速度、加速度，检查目标是否过期。记录发送、接收、实际采纳的序号，就能看到延迟积在哪一段。若输入是相对位移，直接扔掉中间帧可能连位移也丢了。先还原动作含义，再决定保留哪个目标。超时后应进入该接口已验证的保持或受控停止流程。

## VLA 给了一段 action，怎样交给机械臂

[前面讲视觉语言动作模型（Vision-Language-Action，VLA）的文章](/notes/robot-actions-vlm-vla-perception-planning-control)用抓杯子区分了技能和控制步。换到这个工位，同样叫 `action`，一行数据可能要求“肩关节到 0.3 rad”，也可能要求“从观测时的位置再转 0.3 rad”。写执行程序前，先看训练时到底存了什么。

| 表示 | 执行前先确认 |
| --- | --- |
| Joint Position / Joint Position Delta | 关节顺序、绝对角或增量，增量相对本次观测还是上一步目标 |
| Joint Velocity | rad/s、保持时长，何时撤销速度目标 |
| End-Effector Pose / Delta Pose | 哪个 TCP、哪个参考系，平移单位、旋转表示和增量复合顺序 |
| End-Effector Twist | 线速度和角速度的排列、表达坐标系、参考点。空间 twist 的线性部分未必等于 TCP 原点速度 |
| Torque | N·m、关节侧或电机侧、补偿项、周期及饱和限制 |

动作片段（Action Chunk）再加一个时间维度，可以装一串关节位置，也可以装一串增量。[π₀ 原论文][pi]给出了预测动作片段的例子。片段长度说明预测了多少步，不能据此判断动力学可行，也不能直接拿来当驱动器命令。

![关节位置片段、末端增量和抓取目标经不同处理后进入约束检查、执行和反馈](/media/robot-motion-planning-control/assets/action-execution.svg)

### 一段关节位置，第一步已经过期

假定每步间隔 50 ms，策略预测未来 8 步，第一步对应观测后 50 ms。若推理和传输用了 80 ms，结果到手时第一步已经过期，离第二步只剩 20 ms。第二步目标若比当前肩角大 0.04 rad，要在剩余时间赶上，平均速度就得有 2 rad/s。假如允许的速度只有 1 rad/s，再密的插值也赶不上。

执行端先反归一化、还原单位和关节顺序，用时间戳把新片段接到当前状态或已承诺执行的短前缀。检查接缝两侧的位置、速度和加速度，再按伺服周期重采样。超限时结合任务选择重新定时或重新预测，复查碰撞。若胶阀还按原来的时间开关，只拉长运动时间会把胶涂错地方。这里的时序是教学设定，记录方法见[从 rosbag 记录到训练样本](/notes/robot-data-formats)。

### 末端增量相对哪一帧

假定输出是相对观测时工具系的完整刚体增量 $\Delta T$，则目标为 ${}^BT_{S,\rm goal}={}^BT_{S,\rm obs}\Delta T$。若平移是基座系下 TCP 应移动的向量，直接加到基座系位置上。把含旋转的变换从左边乘进去，还会把原位置绕基座原点旋转。这两种动作定义不能靠看向量维数来区分。合成目标后再做连续 IK 或局部速度求解，检查限位和下一段运动。若改用末端速度，也要按实际周期解释增量与速度的换算。

### 上层只给一个抓取目标

视觉给出工件相对相机的位姿，结合曝光时的机械臂状态、手眼标定和抓取偏置，算出预抓取与抓取位姿。规划器负责绕开挡块，最后一段沿槽下降。到位只说明夹爪到了，闭合后还要根据开度、力或视觉检查是否抓住。工件移动就更新场景重规划，抓空就不该继续按带载轨迹搬运。

关节序列可以省掉显式末端 IK，局部跟随也可能不调用全局搜索。模型推理、动作更新和底层伺服各有时钟。排查时，我更关心哪一步目标还在有效期内，哪一层检查过这段运动，跟踪偏差多大时会触发重新规划。

## 先把三条曲线对齐再排查

把规划参考、控制器实际采纳的指令和实测反馈画在一起。插补、限幅或替换目标，都可能让第二条曲线偏离第一条。三者要用同一时基、关节顺序和单位。控制器内部目标若读不到，就标清日志只到发送端，不能把最后一次发送值当成控制器已经执行的值。

| 现象 | 应记录的数据 | 可能原因 | 验证方法 | 处理方向 |
| --- | --- | --- | --- | --- |
| MoveJ 到了，中途扫到挡块 | 关节参考、反馈、工具和工件模型 | 只查了终点或 TCP | 按两组关节角分别回放全臂间隙 | 更新附着物，换路径或搜索绕行 |
| MoveL 两端可达，中途失败 | 首个失败位置、IK 分支、限位和返回码 | 中段不可达、碰撞或关节超速 | 沿线细分，先查静态解再查速度 | 几何失败改路径，速度超限重新定时 |
| TCP 匀速，某轴突然加快 | 展开角、参考速度、Jacobian、目标方向 | 近奇异或换支 | 核对相邻解、弱方向投影和 FK | 调整姿态、连续选支、限制进度 |
| 每个示教点都停 | 节点速度、过渡参数、等待和队列时间 | 零速边界或下一段来晚 | 检查点前后参考和提交时刻 | 合并规划，按容差开放过渡 |
| 设置半径后漏过目标点 | 实际路径、路点、过渡区 | 允许切角或过渡重叠 | 算点到路径距离，查警告 | 必到点取消过渡，调整邻点间距 |
| 设很快却达不到 | 行程、限速、加速度、缩放和指定时间 | 距离短或某轴先到上限 | 算 $V^2/A$，逐轴查峰值 | 核对时间优先级，调整节拍 |
| 短距离明显顿挫 | 周期、加速度、jerk、段间速度 | 加速度跳变或重复起停 | 放大段间参考，比较平滑前后 | 连续拼接，按能力限 jerk |
| 关节轨迹连续但实机抖动 | 参考导数、实际指令、反馈和电流 | 插补不光滑、通信抖动、跟踪异常 | 查时间间隔与误差出现的先后 | 先修输入时序，再查负载、机械和伺服 |
| 高频发位置后越来越慢 | 发送、接收和采纳时间，队列长度 | 旧命令积压 | 画指令年龄随时间的曲线 | 限制缓存，按动作语义处理过期目标 |
| VLA 动作合理，接起来却跳 | 原始动作、基准状态、片段时间和首尾速度 | 增量基准错或片段错位 | 离线重建交界处的绝对目标 | 统一时基、重新拼接或重规划 |

## 再看开头那段程序

取件前，检查初始配置和到 `q_above` 的全臂扫掠范围，空行程才选 MoveJ。到夹具上方先停稳，保持夹爪朝向，沿槽用 MoveL 下降。闭合确认后更新负载和碰撞模型，沿同一条线抬升，直到工件也完全离开槽口。记住上方的六个角，只能帮我们找回终点。

搬运要带着工件模型找路。放件时先确认工件有支撑，再松开、退出。换胶枪后重新核对 TCP、负载与工件坐标系。

允许倒圆的角用 MoveP，按图纸走的圆弧用 MoveC。开头那段程序不能直接拿去连续出胶。即使先不看圆弧入口的 `r=0`，前两个拐角设的 5 mm 半径和 200 mm/s，按本文的相切直角模型和法向加速度限制就已经冲突。还要检查直线与圆弧的切向、姿态和速度能否接上，核实平台支持的衔接方式。若过渡会切掉规定的圆弧，就要把相切的直线和圆弧作为连续轮廓一起规划，把加减速留在允许的引入、引出段。最后关胶、退离工件，确认回程无遮挡再 MoveJ 回初始姿态。

验收夹爪，量的是退出途中工件离槽壁最近还有多远。验收胶嘴，则要把到轮廓的距离、沿程速度和出胶信号画在一起。

## 参考资料

1. Kevin M. Lynch、Frank C. Park，*Modern Robotics: Mechanics, Planning, and Control*，2017。[动力学][m8]、[轨迹生成][m11]、[运动规划][m1]、[机器人控制][m4]。公式采用本文的几何速度和单位约定。
2. UR SW 5.21 [PolyScope Move][pol]、[Blend Parameters][bp]、[Blend Trajectories][bt]，URScript [movej][urj]、[movel][url]、[movep][urp]、[movec][urc]、[servoj][urs]、[speedj][sj]、[speedl][ssl]。另查 [SW 5.23 力矩接口][torque]和 [ur_rtde 1.6.6][rtde]。
3. [ABB RAPID 技术手册][abb]，3HAC050917-001 Rev AC，第 1.145、1.151、1.156、3.102 节。[KUKA.PLC mxAutomation 功能块][kuka]。
4. [MoveIt 2 规划管线][pipeline]、[运动学配置][kin]、[Pilz][pilz]、[时间参数化][time]。[OMPL 1.6.0 规划器][om]和[有效性检查][valid]。
5. Kuffner、LaValle，[RRT-Connect][rrt]，2000。Karaman、Frazzoli，[Sampling-based Algorithms for Optimal Motion Planning][optimal]，2011。
6. Pham、Pham，[基于可达性分析的时间最优路径参数化][topp]和 [toppra 文档][ta]。Berscheid、Kröger，[限 jerk 在线轨迹生成][otg]和 [Ruckig v0.15.3][code]。
7. ROS 2 Jazzy [ros2_control][control]、[JTC][jtc]、[轨迹表示][traj]和[导纳控制器][adm]。[Pinocchio 动力学][pin]、[ODrive 级联控制][loop]。
8. Black 等，[π₀: A Vision-Language-Action Flow Model for General Robot Control][pi]，2024。用于动作片段的模型实例。

[m1]: https://modernrobotics.northwestern.edu/nu-gm-book-resource/10-2-c-space-obstacles/
[m2]: https://modernrobotics.northwestern.edu/nu-gm-book-resource/10-5-sampling-methods-for-motion-planning-part-1-of-2/
[m3]: https://modernrobotics.northwestern.edu/nu-gm-book-resource/10-5-sampling-methods-for-motion-planning-part-2-of-2/
[m4]: https://modernrobotics.northwestern.edu/nu-gm-book-resource/11-1-control-system-overview/
[m5]: https://modernrobotics.northwestern.edu/nu-gm-book-resource/11-4-motion-control-with-torque-or-force-inputs-part-1-of-3/
[m7]: https://modernrobotics.northwestern.edu/nu-gm-book-resource/11-4-motion-control-with-torque-or-force-inputs-part-3-of-3/
[m8]: https://modernrobotics.northwestern.edu/nu-gm-book-resource/8-1-lagrangian-formulation-of-dynamics-part-2-of-2/
[m9]: https://modernrobotics.northwestern.edu/nu-gm-book-resource/8-3-newton-euler-inverse-dynamics/
[m10]: https://modernrobotics.northwestern.edu/nu-gm-book-resource/9-1-and-9-2-point-to-point-trajectories-part-1-of-2/
[m11]: https://modernrobotics.northwestern.edu/nu-gm-book-resource/9-1-and-9-2-point-to-point-trajectories-part-2-of-2/
[m12]: https://modernrobotics.northwestern.edu/nu-gm-book-resource/9-4-time-optimal-time-scaling-part-1-of-3/
[sl]: https://docs.scipy.org/doc/scipy/reference/generated/scipy.spatial.transform.Slerp.html
[urj]: https://www.universal-robots.com/manuals/EN/HTML/SW5_21/Content/prod-scriptmanual/all_scripts/movej_qa14v105t0r.htm
[url]: https://www.universal-robots.com/manuals/EN/HTML/SW5_21/Content/prod-scriptmanual/all_scripts/movel_posea12v025t.htm
[urp]: https://www.universal-robots.com/manuals/EN/HTML/SW5_21/Content/prod-scriptmanual/all_scripts/movep_posea12v025r.htm
[urc]: https://www.universal-robots.com/manuals/EN/HTML/SW5_21/Content/prod-scriptmanual/all_scripts/movec_pose_via_pose_toa1.htm
[pol]: https://www.universal-robots.com/manuals/EN/HTML/SW5_21/Content/prod-usr-man/software/PolyScope/content/BasicProgNodes/commandtab_move_en.htm
[bp]: https://www.universal-robots.com/manuals/EN/HTML/SW5_21/Content/prod-usr-man/software/PolyScope/content/BasicProgNodes/commandtab_way_blend_para.htm
[bt]: https://www.universal-robots.com/manuals/EN/HTML/SW5_21/Content/prod-usr-man/software/PolyScope/content/BasicProgNodes/commandtab_way_blend_traj.htm
[urs]: https://www.universal-robots.com/manuals/EN/HTML/SW5_21/Content/prod-scriptmanual/all_scripts/servoj_qavt0-008lookahead_time.htm
[sj]: https://www.universal-robots.com/manuals/EN/HTML/SW5_21/Content/prod-scriptmanual/all_scripts/speedj_qdat.htm
[ssl]: https://www.universal-robots.com/manuals/EN/HTML/SW5_21/Content/prod-scriptmanual/all_scripts/speedl_xd_a_t_aRot_a.htm
[torque]: https://www.universal-robots.com/manuals/EN/HTML/SW5_23/Content/prod-scriptmanual/all_scripts/direct_torque.htm
[rtde]: https://sdurobotics.gitlab.io/ur_rtde/pages/reference/api.html
[abb]: https://search.abb.com/library/Download.aspx?DocumentID=3HAC050917-001&LanguageCode=en&DocumentPartId=&Action=Launch
[kuka]: https://www.kuka.com/en-de/products/robotics-systems/software/hub-technologies/kuka-plc-mxautomation
[planning]: https://moveit.picknik.ai/main/doc/concepts/motion_planning.html
[pipeline]: https://moveit.picknik.ai/main/doc/examples/motion_planning_pipeline/motion_planning_pipeline_tutorial.html
[pilz]: https://moveit.picknik.ai/main/doc/how_to_guides/pilz_industrial_motion_planner/pilz_industrial_motion_planner.html
[time]: https://moveit.picknik.ai/main/doc/examples/time_parameterization/time_parameterization_tutorial.html
[proc]: https://moveit.picknik.ai/main/doc/concepts/trajectory_processing.html
[move]: https://moveit.picknik.ai/main/doc/concepts/move_group.html
[kin]: https://moveit.picknik.ai/main/doc/examples/kinematics_configuration/kinematics_configuration_tutorial.html
[om]: https://raw.githubusercontent.com/ompl/ompl/1.6.0/doc/markdown/planners.md
[valid]: https://raw.githubusercontent.com/ompl/ompl/1.6.0/doc/markdown/stateValidation.md
[rrt]: https://lavalle.pl/papers/KufLav00.pdf
[optimal]: https://arxiv.org/pdf/1105.1186
[otg]: https://arxiv.org/pdf/2105.04830
[ruckig]: https://raw.githubusercontent.com/pantor/ruckig/v0.15.3/README.md
[code]: https://raw.githubusercontent.com/pantor/ruckig/v0.15.3/include/ruckig/ruckig.hpp
[topp]: https://arxiv.org/pdf/1707.07239
[ta]: https://hungpham2511.github.io/toppra/
[ros]: https://docs.ros.org/en/jazzy/Concepts/Basic.html
[control]: https://control.ros.org/jazzy/doc/getting_started/getting_started.html
[jtc]: https://control.ros.org/jazzy/doc/ros2_controllers/joint_trajectory_controller/doc/userdoc.html
[traj]: https://control.ros.org/jazzy/doc/ros2_controllers/joint_trajectory_controller/doc/trajectory.html
[pin]: https://docs.ros.org/en/jazzy/p/pinocchio/doc/a-features/g-dynamic.html
[adm]: https://control.ros.org/jazzy/doc/ros2_controllers/admittance_controller/doc/userdoc.html
[loop]: https://docs.odriverobotics.com/v/latest/manual/control.html
[pi]: https://arxiv.org/html/2410.24164v1
